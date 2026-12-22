import { getState, commit, requireRole, nowStamp, todayIso, addEmailLog, WorkflowError } from '../store.js';
import { ROLES, ROLE_LABELS, EVALUATION_STATUSES, INTERVIEW_STATUSES } from '../../config/workflow.js';
import {
  audit,
  validationError,
  requireText,
  forbiddenError,
  stateError,
  mustFindRec,
  mustFindCand,
  mustFindInterview,
  mustFindEvaluation,
  timeToMinutes,
  rangesOverlap,
  isIsoDate,
  isTime,
  ACTIVE_INTERVIEW_STATUSES,
  createEvaluationSheet,
  criteriaFromSkills,
  getGridSkills,
  pushCandidateHistory,
} from './helpers.js';

const RECOMMENDATIONS = ['favorable', 'reservations', 'unfavorable'];
const AVAILABILITY_TYPES = ['available', 'unavailable', 'withdrawal'];

function findOperationalUser(name) {
  return getState().users.find((u) => u.name === name && u.role === ROLES.EVALUATEUR_OPERATIONNEL);
}

function requireOperationalEvaluator(name) {
  const user = findOperationalUser(name);
  if (!user) {
    throw validationError(`Évaluateur opérationnel inconnu : « ${name} ».`);
  }
  return user;
}

/* -------------------------------------------------------------------------- */
/* Détection de conflits (planning, disponibilités, autres entretiens)        */
/* -------------------------------------------------------------------------- */

export function findSlotConflicts({
  date,
  time,
  durationMinutes = 60,
  evaluators = [],
  candidateId = null,
  excludeInterviewId = null,
}) {
  const conflicts = [];
  if (!isIsoDate(date) || !isTime(time)) {
    throw validationError('Date ou heure de créneau invalide.');
  }
  const start = timeToMinutes(time);
  const end = start + Number(durationMinutes || 60);
  if (end > 24 * 60) {
    throw validationError('Le créneau dépasse la fin de journée.');
  }
  const snapshot = getState();
  const candidate = candidateId ? snapshot.candidates.find((c) => c.id === candidateId) : null;

  evaluators.forEach((name) => {
    snapshot.availabilities
      .filter(
        (a) =>
          a.evaluatorName === name &&
          a.date === date &&
          ['unavailable', 'withdrawal'].includes(a.type) &&
          rangesOverlap(start, end, timeToMinutes(a.start), timeToMinutes(a.end)),
      )
      .forEach((a) => {
        conflicts.push({
          kind: 'availability',
          evaluatorName: name,
          availabilityId: a.id,
          message: `Conflit évaluateur : ${name} est ${a.type === 'withdrawal' ? 'en désistement' : 'indisponible'} le ${date} de ${a.start} à ${a.end}${a.reason ? ` (« ${a.reason} »)` : ''}.`,
        });
      });
  });

  snapshot.interviews
    .filter((i) => {
      if (i.id === excludeInterviewId) return false;
      if (!ACTIVE_INTERVIEW_STATUSES.includes(i.status)) return false;
      if (i.date !== date) return false;
      const iStart = timeToMinutes(i.time);
      const iEnd = iStart + Number(i.durationMinutes || 60);
      if (!rangesOverlap(start, end, iStart, iEnd)) return false;
      const sharedEvaluator = (i.evaluators || []).some((e) => evaluators.includes(e));
      const sameCandidate = candidateId && i.candidateId === candidateId;
      return sharedEvaluator || sameCandidate;
    })
    .forEach((i) => {
      const shared = (i.evaluators || []).filter((e) => evaluators.includes(e));
      if (shared.length > 0) {
        conflicts.push({
          kind: 'interview-evaluator',
          evaluatorName: shared[0],
          interviewId: i.id,
          message: `Conflit évaluateur : ${shared.join(', ')} ${shared.length > 1 ? 'sont déjà mobilisés' : 'est déjà mobilisé'} sur l'entretien ${i.id} (${i.candidateName}) le ${date} à ${i.time}.`,
        });
      }
      if (candidateId && i.candidateId === candidateId && (i.evaluators || []).every((e) => !evaluators.includes(e))) {
        conflicts.push({
          kind: 'interview-candidate',
          interviewId: i.id,
          message: `Conflit candidat : ${candidate?.name || i.candidateName} a déjà un entretien actif (${i.id}) sur ce créneau.`,
        });
      }
    });

  return conflicts;
}

/* -------------------------------------------------------------------------- */
/* Évaluateur interne — planification des entretiens (étape 6/7)              */
/* -------------------------------------------------------------------------- */

export function scheduleInterview({
  recruitmentId,
  candidateId,
  type = 'Entretien opérationnel',
  date,
  time,
  durationMinutes = 60,
  modality = 'Visioconférence (Teams)',
  location = 'Lien Teams envoyé par courriel',
  whoMeet = '',
  prepare = '',
  evaluators,
  assignedSkills,
  actor,
}) {
  const who = requireRole(actor, 'interview.schedule');
  const rec = mustFindRec(recruitmentId);
  if (rec.status !== 'progress') {
    throw stateError('Ce recrutement n’est pas en cours : impossible de planifier un entretien.');
  }
  if (rec.currentStep < 6) {
    throw stateError(
      "La planification des entretiens intervient à l'étape 6, après transmission de la présélection par le recruteur.",
    );
  }
  if (rec.currentStep > 7 && rec.additionalEvaluation?.status !== 'requested') {
    throw stateError(
      "La phase d'évaluation est terminée : la synthèse a été transmise à la DRH.",
    );
  }
  if (!rec.gridLocked) {
    throw stateError("La grille d'évaluation doit être verrouillée avant de planifier un entretien.");
  }
  const cand = mustFindCand(candidateId);
  if (cand.recruitmentId !== rec.id) {
    throw validationError("Ce candidat n'appartient pas à ce recrutement.");
  }
  const isAdditionalPending = rec.additionalEvaluation?.status === 'requested';
  const round = isAdditionalPending ? Number(rec.additionalEvaluation.round) || 2 : 1;

  if (round === 1 && cand.stage !== 'shortlisted') {
    throw stateError(
      `Seule une candidature présélectionnée peut être planifiée (statut actuel de ${cand.name} : ${cand.stage}).`,
    );
  }
  if (round > 1 && !['finalist', 'shortlisted'].includes(cand.stage)) {
    throw stateError(
      `Le tour d'évaluation complémentaire n°${round} ne concerne que les finalistes (statut actuel de ${cand.name} : ${cand.stage}).`,
    );
  }
  if (!cand.responsableOpinion) {
    throw stateError(
      `L'avis du Responsable sur la présélection de ${cand.name} est requis avant de planifier un entretien (étape 6).`,
    );
  }
  if (cand.responsableOpinion.decision === 'unfavorable') {
    throw stateError(
      `Le Responsable a émis un avis défavorable sur ${cand.name} : la planification est bloquée.`,
    );
  }
  const existing = getState().interviews.find(
    (i) => i.candidateId === candidateId && (Number(i.round) || 1) === round && i.status !== 'cancelled',
  );
  if (existing) {
    throw stateError(
      `Un entretien actif existe déjà pour ${cand.name} sur ce tour (${existing.id} — ${existing.date} à ${existing.time}).`,
    );
  }

  if (!isIsoDate(date) || !isTime(time)) {
    throw validationError('Renseignez une date (AAAA-MM-JJ) et une heure (HH:MM) valides.');
  }
  if (date < todayIso()) {
    throw validationError('La date de l’entretien ne peut pas être dans le passé.');
  }
  const duration = Math.max(15, Number(durationMinutes) || 60);
  if (!Array.isArray(evaluators) || evaluators.length === 0) {
    throw validationError('Désignez au moins un évaluateur opérationnel.');
  }
  const cleanEvaluators = [...new Set(evaluators.map((e) => String(e).trim()).filter(Boolean))];
  cleanEvaluators.forEach(requireOperationalEvaluator);

  const gridSkillNames = getGridSkills(rec).map((s) => s.name);
  if (!Array.isArray(assignedSkills) || assignedSkills.length === 0) {
    throw validationError('Attribuez au moins une compétence de la grille aux évaluateurs.');
  }
  const cleanSkills = [...new Set(assignedSkills)];
  const unknownSkills = cleanSkills.filter((s) => !gridSkillNames.includes(s));
  if (unknownSkills.length > 0) {
    throw validationError(
      `Compétence(s) hors grille d'évaluation : ${unknownSkills.join(', ')}.`,
    );
  }

  const conflicts = findSlotConflicts({
    date,
    time,
    durationMinutes: duration,
    evaluators: cleanEvaluators,
    candidateId,
  });
  if (conflicts.length > 0) {
    throw new WorkflowError(
      `Créneau indisponible — ${conflicts.map((c) => c.message).join(' ')}`,
      'CONFLICT',
    );
  }

  const stamp = nowStamp();
  const id = `INT-${String(
    Math.max(
      910,
      ...getState()
        .interviews.map((i) => Number(String(i.id).replace(/\D/g, '')) || 0),
    ) + 1,
  )}`;
  const interview = {
    id,
    recruitmentId: rec.id,
    candidateId: cand.id,
    candidateName: cand.name,
    type: String(type || 'Entretien opérationnel').trim() || 'Entretien opérationnel',
    date,
    time,
    durationMinutes: duration,
    modality: String(modality || '').trim() || 'Visioconférence (Teams)',
    location: String(location || '').trim(),
    whoMeet: String(whoMeet || '').trim() || `${cleanEvaluators.join(' et ')} (évaluateurs opérationnels)`,
    prepare: String(prepare || '').trim(),
    evaluators: cleanEvaluators,
    assignedSkills: cleanSkills,
    status: 'proposed',
    candidateReply: 'pending',
    hasConflict: false,
    conflictNote: '',
    rescheduleProposal: '',
    round,
    rsvpToken: `RSVP-${id.replace(/\D/g, '')}-${cand.id.replace(/\D/g, '')}`,
    createdAt: stamp,
    history: [
      {
        date: stamp,
        actor: who.name,
        from: '—',
        to: `${date} ${time} — ${cleanEvaluators.join(', ')}`,
        strategy: round > 1 ? `Planification initiale (tour complémentaire n°${round})` : 'Planification initiale',
      },
    ],
  };
  getState().interviews = [interview, ...getState().interviews];

  cleanEvaluators.forEach((evaluatorName) => {
    createEvaluationSheet({ interviewId: id, rec, cand, evaluatorName, round });
  });

  const previousStage = cand.stage;
  cand.stage = 'interview';
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: 'interview',
    reason: `Entretien ${id} planifié le ${date} à ${time} (${cleanEvaluators.join(', ')})${round > 1 ? ` — tour complémentaire n°${round}` : ''}.`,
  });
  getState().candidates = [...getState().candidates];

  addEmailLog({
    candidateName: cand.name,
    candidateEmail: cand.email,
    recruitmentId: rec.id,
    recruitmentTitle: rec.title,
    template: 'Invitation entretien',
    subject: `Doxa — Invitation à votre entretien (${rec.title})`,
    body: `Bonjour ${cand.name},\n\nNous avons le plaisir de vous proposer un entretien pour le poste « ${rec.title} » le ${date} à ${time} (durée ${duration} min).\nModalité : ${interview.modality}${interview.location ? ` — ${interview.location}` : ''}.\nMerci de confirmer ce créneau ou de proposer une autre disponibilité.\n\nCordialement,\nL’équipe recrutement Doxa`,
    trigger: 'Planification entretien',
  });

  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    recruitmentId: rec.id,
    action: `Planification de l'entretien ${id} pour ${cand.name} le ${date} à ${time}`,
    before: `${cand.name} — ${previousStage} (avis Responsable : ${cand.responsableOpinion.decision})`,
    after: `Entretien ${id} proposé (tour ${round}) — évaluateurs : ${cleanEvaluators.join(', ')} — compétences attribuées : ${cleanSkills.join(', ')} — ${cleanEvaluators.length} fiche(s) d'évaluation créée(s) au statut « Manquante ». Invitation journalisée.`,
  });
  commit();
  return interview;
}

export function recordCandidateReply({ interviewId, reply, note = '', actor }) {
  const who = requireRole(actor, 'interview.reply');
  const interview = mustFindInterview(interviewId);
  if (!['proposed', 'confirmed', 'change_requested', 'needs_rescheduling'].includes(interview.status)) {
    throw stateError(
      `La réponse du candidat ne peut plus être enregistrée (entretien ${interview.status}).`,
    );
  }
  const rec = mustFindRec(interview.recruitmentId);
  const previousStatus = interview.status;
  const stamp = nowStamp();
  let nextStatus;
  let label;
  if (reply === 'accepted') {
    nextStatus = 'confirmed';
    label = 'confirmé par le candidat';
  } else if (reply === 'change_requested') {
    nextStatus = 'change_requested';
    label = 'autre créneau demandé par le candidat';
  } else {
    throw validationError('Réponse inconnue : utilisez « accepted » ou « change_requested ».');
  }
  if (previousStatus === nextStatus) {
    throw stateError(`L'entretien est déjà au statut « ${INTERVIEW_STATUSES[nextStatus].label} ».`);
  }
  const cleanNote = String(note || '').trim();
  interview.status = nextStatus;
  interview.candidateReply = reply;
  interview.hasConflict = false;
  interview.conflictNote = '';
  interview.history = [
    ...(interview.history || []),
    {
      date: stamp,
      actor: who.name,
      from: INTERVIEW_STATUSES[previousStatus]?.label || previousStatus,
      to: `Réponse candidat : ${label}${cleanNote ? ` — ${cleanNote}` : ''}`,
      strategy: `Réponse du candidat enregistrée par ${who.name}`,
    },
  ];
  getState().interviews = [...getState().interviews];
  audit({
    actor: who.name,
    role: ROLE_LABELS[who.role],
    recruitmentId: rec.id,
    action: `Réponse du candidat ${interview.candidateName} enregistrée sur l'entretien ${interview.id} : ${label}`,
    before: `${interview.id} — ${INTERVIEW_STATUSES[previousStatus]?.label || previousStatus}`,
    after: `${interview.id} — ${INTERVIEW_STATUSES[nextStatus].label}${cleanNote ? `. Note : ${cleanNote}` : ''}`,
  });
  commit();
  return interview;
}

export function rescheduleInterview({
  interviewId,
  newDate,
  newTime,
  newEvaluators,
  strategy = 'move',
  reason = '',
  actor,
}) {
  const who = requireRole(actor, 'interview.reschedule');
  const interview = mustFindInterview(interviewId);
  if (!['proposed', 'confirmed', 'change_requested', 'needs_rescheduling'].includes(interview.status)) {
    throw stateError(
      `Cet entretien ne peut pas être reprogrammé (statut « ${INTERVIEW_STATUSES[interview.status]?.label || interview.status} »).`,
    );
  }
  const rec = mustFindRec(interview.recruitmentId);
  const stamp = nowStamp();
  const cleanReason = requireText(
    reason,
    'Indiquez le motif de la reprogrammation (obligatoire et tracé).',
  );
  const oldDate = interview.date;
  const oldTime = interview.time;
  const oldEvaluators = [...(interview.evaluators || [])];
  const oldStatus = interview.status;
  const oldSlotLabel = `${oldDate} ${oldTime} — ${oldEvaluators.join(', ')}`;

  /* --- Option : demander de nouvelles disponibilités au candidat (ancien créneau libéré) --- */
  if (strategy === 'ask_availability') {
    const updated = {
      ...interview,
      status: 'change_requested',
      candidateReply: 'change_requested',
      hasConflict: false,
      conflictNote: '',
      rescheduleProposal: '',
      history: [
        ...(interview.history || []),
        {
          date: stamp,
          actor: who.name,
          from: oldSlotLabel,
          to: `Demande de nouvelles disponibilités au candidat (ancien créneau ${oldDate} ${oldTime} libéré)`,
          strategy: cleanReason,
        },
      ],
    };
    getState().interviews = getState().interviews.map((i) => (i.id === interviewId ? updated : i));
    addEmailLog({
      candidateName: interview.candidateName,
      recruitmentId: rec.id,
      recruitmentTitle: rec.title,
      template: 'Modification de créneau',
      subject: `Doxa — Nouveaux créneaux souhaités (${rec.title})`,
      body: `Bonjour ${interview.candidateName},\n\nLe créneau du ${oldDate} à ${oldTime} ne peut être maintenu. Merci de nous communiquer vos nouvelles disponibilités pour votre entretien « ${rec.title} ».\n\nCordialement,\nL’équipe recrutement Doxa`,
      trigger: 'Reprogrammation entretien',
    });
    audit({
      actor: who.name,
      role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
      recruitmentId: rec.id,
      action: `Demande de nouvelles disponibilités au candidat ${interview.candidateName} (entretien ${interview.id})`,
      before: `${oldSlotLabel} (${INTERVIEW_STATUSES[oldStatus]?.label || oldStatus})`,
      after: `Ancien créneau libéré — 1 message consolidé envoyé au candidat. Motif : ${cleanReason}`,
    });
    commit();
    return updated;
  }

  if (!['move', 'replace_evaluator'].includes(strategy)) {
    throw validationError('Stratégie de reprogrammation inconnue.');
  }

  const targetDate = newDate || interview.date;
  const targetTime = newTime || interview.time;
  if (!isIsoDate(targetDate) || !isTime(targetTime)) {
    throw validationError('Renseignez une date et une heure valides pour le nouveau créneau.');
  }
  if (targetDate < todayIso()) {
    throw validationError('La nouvelle date ne peut pas être dans le passé.');
  }
  const targetEvaluators =
    Array.isArray(newEvaluators) && newEvaluators.length > 0
      ? [...new Set(newEvaluators.map((e) => String(e).trim()).filter(Boolean))]
      : [...oldEvaluators];
  targetEvaluators.forEach(requireOperationalEvaluator);

  const slotChanged = targetDate !== oldDate || targetTime !== oldTime;
  const evaluatorsChanged =
    targetEvaluators.length !== oldEvaluators.length ||
    targetEvaluators.some((e) => !oldEvaluators.includes(e));
  if (!slotChanged && !evaluatorsChanged) {
    throw validationError('Aucune modification : le créneau et les évaluateurs sont inchangés.');
  }

  const added = targetEvaluators.filter((e) => !oldEvaluators.includes(e));
  const removed = oldEvaluators.filter((e) => !targetEvaluators.includes(e));

  // Un évaluateur retiré ne doit pas avoir déjà commencé sa fiche
  removed.forEach((name) => {
    const sheet = getState().evaluations.find(
      (e) => e.interviewId === interviewId && e.evaluatorName === name && e.status !== 'missing',
    );
    if (sheet) {
      throw stateError(
        `Impossible de retirer ${name} : sa fiche d'évaluation (${sheet.id}) est déjà engagée (${EVALUATION_STATUSES[sheet.status]?.label || sheet.status}).`,
      );
    }
  });

  const conflicts = findSlotConflicts({
    date: targetDate,
    time: targetTime,
    durationMinutes: interview.durationMinutes || 60,
    evaluators: targetEvaluators,
    candidateId: interview.candidateId,
    excludeInterviewId: interview.id,
  });
  if (conflicts.length > 0) {
    throw new WorkflowError(
      `Créneau indisponible — ${conflicts.map((c) => c.message).join(' ')}`,
      'CONFLICT',
    );
  }

  // Fiches : suppression des fiches vierges des évaluateurs retirés, création pour les ajoutés
  let removedSheets = 0;
  let addedSheets = 0;
  if (removed.length > 0) {
    const before = getState().evaluations.length;
    getState().evaluations = getState().evaluations.filter(
      (e) => !(e.interviewId === interviewId && removed.includes(e.evaluatorName) && e.status === 'missing'),
    );
    removedSheets = before - getState().evaluations.length;
  }
  const cand = mustFindCand(interview.candidateId);
  added.forEach((evaluatorName) => {
    createEvaluationSheet({
      interviewId: interview.id,
      rec,
      cand,
      evaluatorName,
      round: Number(interview.round) || 1,
    });
    addedSheets += 1;
  });

  const updated = {
    ...interview,
    date: targetDate,
    time: targetTime,
    evaluators: targetEvaluators,
    whoMeet: evaluatorsChanged
      ? `${targetEvaluators.join(' et ')} (évaluateurs opérationnels)`
      : interview.whoMeet,
    status: 'proposed',
    candidateReply: 'pending',
    hasConflict: false,
    conflictNote: '',
    rescheduleProposal: '',
    lastRescheduleReason: cleanReason,
    history: [
      ...(interview.history || []),
      {
        date: stamp,
        actor: who.name,
        from: oldSlotLabel,
        to: `${targetDate} ${targetTime} — ${targetEvaluators.join(', ')}`,
        strategy: cleanReason,
      },
    ],
  };
  getState().interviews = getState().interviews.map((i) => (i.id === interviewId ? updated : i));
  getState().candidates = [...getState().candidates];

  // Un seul message consolidé par candidat (jamais un e-mail par évaluateur)
  addEmailLog({
    candidateName: interview.candidateName,
    recruitmentId: rec.id,
    recruitmentTitle: rec.title,
    template: 'Modification de créneau',
    subject: `Doxa — Mise à jour de votre entretien (${targetDate} à ${targetTime})`,
    body: `Bonjour ${interview.candidateName},\n\nVotre entretien pour le poste « ${rec.title} » est reprogrammé au ${targetDate} à ${targetTime} (durée ${interview.durationMinutes || 60} min). Ce nouveau créneau remplace définitivement l’ancien (${oldDate} à ${oldTime}).\nModalité : ${interview.modality}${interview.location ? ` — ${interview.location}` : ''}.\nMerci de confirmer ce nouveau créneau.\n\nCordialement,\nL’équipe recrutement Doxa`,
    trigger: 'Reprogrammation entretien',
  });

  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    recruitmentId: rec.id,
    action: `Reprogrammation de l'entretien ${interview.id} de ${interview.candidateName}`,
    before: `${oldSlotLabel} (${INTERVIEW_STATUSES[oldStatus]?.label || oldStatus})`,
    after: `${targetDate} ${targetTime} — ${targetEvaluators.join(', ')} (proposé — candidat à reconfirmer). ${slotChanged ? 'Ancien créneau libéré. ' : ''}${
      removed.length || added.length
        ? `Remplacement : ${removed.join(', ') || '—'} → ${added.join(', ') || '—'} (${removedSheets} fiche(s) vierge(s) supprimée(s), ${addedSheets} créée(s)). `
        : ''
    }1 message consolidé envoyé à ${interview.candidateName}. Motif : ${cleanReason}`,
  });
  commit();
  return updated;
}

/** Alias de compatibilité */
export function applyInterviewReschedule({ interviewId, newDate, newTime, newEvaluators, reason, actor }) {
  return rescheduleInterview({
    interviewId,
    newDate,
    newTime,
    newEvaluators,
    strategy: 'move',
    reason: reason || 'Reprogrammation manuelle du créneau.',
    actor,
  });
}

/* -------------------------------------------------------------------------- */
/* Évaluateur interne — suivi des fiches                                       */
/* -------------------------------------------------------------------------- */

export function remindMissingEvaluation({ evaluationId, actor }) {
  const who = requireRole(actor, 'evaluation.remind');
  const ev = mustFindEvaluation(evaluationId);
  if (ev.status === 'submitted' && ev.locked) {
    throw stateError(`La fiche ${ev.id} est déjà soumise et verrouillée : aucune relance nécessaire.`);
  }
  const stamp = nowStamp();
  ev.remindedAt = stamp;
  ev.reminderCount = (ev.reminderCount || 0) + 1;
  ev.history = [
    ...(ev.history || []),
    {
      date: stamp,
      actor: who.name,
      action: 'Relance envoyée',
      reason: `Relance n°${ev.reminderCount} adressée à ${ev.evaluatorName}`,
    },
  ];
  getState().evaluations = [...getState().evaluations];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    recruitmentId: ev.recruitmentId,
    action: `Relance de ${ev.evaluatorName} pour la fiche ${ev.id} de ${ev.candidateName} (${ev.status})`,
    before: `${EVALUATION_STATUSES[ev.status]?.label || ev.status}${ev.updatedAt ? ` — dernier enregistrement ${ev.updatedAt}` : ''}`,
    after: `Relance n°${ev.reminderCount} envoyée le ${stamp}`,
  });
  commit();
  return ev;
}

export function closeEvaluationPhase({ recruitmentId, actor }) {
  const who = requireRole(actor, 'evaluation.close_phase');
  const rec = mustFindRec(recruitmentId);
  if (rec.currentStep < 7) {
    throw stateError("La phase d'évaluation n'a pas encore commencé (étape 7).");
  }
  const sheets = getState().evaluations.filter((e) => e.recruitmentId === recruitmentId);
  const incomplete = sheets.filter((e) => !(e.status === 'submitted' && e.locked));
  if (incomplete.length > 0) {
    throw stateError(
      `Clôture impossible : ${incomplete.length} fiche(s) non soumise(s) — ${incomplete
        .slice(0, 5)
        .map((e) => `${e.candidateName}/${e.evaluatorName}`)
        .join(', ')}${incomplete.length > 5 ? '…' : ''}.`,
    );
  }
  const stamp = nowStamp();
  const updated = { ...rec, evaluationClosedAt: stamp, updatedAt: todayIso() };
  getState().recruitments = getState().recruitments.map((r) => (r.id === recruitmentId ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    recruitmentId,
    action: `Clôture de la phase d'évaluation (${sheets.length} fiche(s) soumises et verrouillées)`,
    before: 'Fiches en cours de complétion',
    after: 'Phase d’évaluation clôturée — synthèse comparative possible par le recruteur',
  });
  commit();
  return updated;
}

/* -------------------------------------------------------------------------- */
/* Évaluateur opérationnel — fiches d'évaluation (étape 7)                    */
/* -------------------------------------------------------------------------- */

function validateCompletedSheet({ criteria, globalComment, recommendation }) {
  if (!Array.isArray(criteria) || criteria.length === 0) {
    throw validationError("La fiche d'évaluation ne contient aucun critère.");
  }
  criteria.forEach((c) => {
    if (!Number.isFinite(Number(c.score)) || c.score === null || c.score === '') {
      throw validationError(`Critère « ${c.name} » : la note est obligatoire (0 à 20).`);
    }
    const score = Number(c.score);
    if (score < 0 || score > 20) {
      throw validationError(`Critère « ${c.name} » : la note doit être comprise entre 0 et 20.`);
    }
    if (!String(c.observation || '').trim()) {
      throw validationError(`Critère « ${c.name} » : l’observation est obligatoire.`);
    }
  });
  if (!RECOMMENDATIONS.includes(recommendation)) {
    throw validationError('La recommandation finale est obligatoire (favorable, réservations ou défavorable).');
  }
  requireText(globalComment, "L'appréciation générale est obligatoire avant soumission.");
}

function mergeCriteria(targetCriteria, inputCriteria) {
  const input = Array.isArray(inputCriteria) ? inputCriteria : [];
  return targetCriteria.map((base) => {
    const found = input.find((c) => c.name === base.name);
    if (!found) return { ...base };
    let score = found.score;
    if (score === '' || score === undefined) score = null;
    if (score !== null) {
      const numeric = Number(score);
      if (!Number.isFinite(numeric)) {
        throw validationError(`Critère « ${base.name} » : la note doit être un nombre.`);
      }
      if (numeric < 0 || numeric > 20) {
        throw validationError(`Critère « ${base.name} » : la note doit être comprise entre 0 et 20.`);
      }
      score = numeric;
    }
    return {
      ...base,
      score,
      observation: String(found.observation ?? base.observation ?? ''),
      evidence: String(found.evidence ?? base.evidence ?? ''),
    };
  });
}

function computeWeightedScore(criteria) {
  const totalWeight = criteria.reduce((sum, c) => sum + (Number(c.weight) || 0), 0) || 100;
  const total = criteria.reduce(
    (sum, c) => sum + (Number(c.score) || 0) * (Number(c.weight) || 0),
    0,
  );
  return Math.round((total / totalWeight) * 10) / 10;
}

function syncAfterEvaluationChange(ev) {
  const rec = mustFindRec(ev.recruitmentId);
  const ival = getState().interviews.find((i) => i.id === ev.interviewId);
  const sheet = getState().evaluations.find((e) => e.id === ev.id);
  const interviewSheets = getState().evaluations.filter((e) => e.interviewId === ev.interviewId);
  const allInterviewDone =
    interviewSheets.length > 0 && interviewSheets.every((e) => e.status === 'submitted' && e.locked);
  if (ival && allInterviewDone && ival.status !== 'completed') {
    ival.history = [
      ...(ival.history || []),
      {
        date: nowStamp(),
        actor: 'Système Doxa',
        from: INTERVIEW_STATUSES[ival.status]?.label || ival.status,
        to: 'Entretien réalisé — toutes les fiches sont soumises et verrouillées',
        strategy: 'Clôture automatique de l’entretien',
      },
    ];
    ival.status = 'completed';
    getState().interviews = [...getState().interviews];
  }
  const cand = getState().candidates.find((c) => c.id === ev.candidateId);
  if (cand) {
    const candSheets = getState().evaluations.filter(
      (e) => e.recruitmentId === ev.recruitmentId && e.candidateId === ev.candidateId,
    );
    const allDone =
      candSheets.length > 0 && candSheets.every((e) => e.status === 'submitted' && e.locked);
    if (allDone && ['interview', 'evaluated'].includes(cand.stage)) {
      cand.stage = 'evaluated';
      const avg = Math.round(
        (candSheets.reduce((s, e) => s + (Number(e.weightedScore) || 0), 0) / candSheets.length) * 10,
      ) / 10;
      pushCandidateHistory(cand, {
        actor: sheet?.evaluatorName || ev.evaluatorName,
        stage: 'evaluated',
        reason: `Toutes les fiches d'évaluation sont soumises et verrouillées (note moyenne pondérée : ${avg}/20).`,
      });
      getState().candidates = [...getState().candidates];
    }
  }
  return rec;
}

export function saveEvaluationSheet({
  evaluationId,
  criteria,
  globalComment = '',
  recommendation = '',
  submit = false,
  actor,
}) {
  const who = requireRole(actor, submit ? 'evaluation.submit' : 'evaluation.save');
  const ev = mustFindEvaluation(evaluationId);
  if (ev.evaluatorName !== who.name) {
    throw forbiddenError(
      `Cette fiche d'évaluation est attribuée à ${ev.evaluatorName} : vous ne pouvez ni la consulter en écriture ni la modifier.`,
    );
  }
  if (ev.locked) {
    throw stateError(
      `Fiche ${ev.id} soumise et verrouillée : toute correction passe par une modification tracée avec motif (amender).`,
    );
  }
  const rec = mustFindRec(ev.recruitmentId);
  if (rec.status !== 'progress') {
    throw stateError('Ce recrutement est clôturé : la fiche ne peut plus être modifiée.');
  }
  if (!rec.gridLocked) {
    throw stateError("La grille d'évaluation doit être verrouillée par le Responsable avant toute saisie.");
  }

  const stamp = nowStamp();
  const previousStatus = ev.status;
  let baseCriteria = ev.criteria || [];
  if (ev.flagged && ev.gridVersion !== rec.gridVersion) {
    // Règle 10 : fiche signalée sur une ancienne version → alignement sur la grille courante en conservant la saisie
    const migratedFrom = ev.gridVersion;
    baseCriteria = criteriaFromSkills(getGridSkills(rec)).map((fresh) => {
      const old = baseCriteria.find((c) => c.name === fresh.name);
      return old ? { ...fresh, score: old.score ?? null, observation: old.observation || '', evidence: old.evidence || '' } : fresh;
    });
    ev.flagged = false;
    ev.flagNote = '';
    ev.gridVersion = rec.gridVersion;
    ev.criteria = baseCriteria;
    ev.history = [
      ...(ev.history || []),
      {
        date: stamp,
        actor: who.name,
        action: `Alignée sur la grille courante ${rec.gridVersion}`,
        reason: `Fiche initialement établie sur ${migratedFrom} — saisie conservée`,
      },
    ];
  }

  const merged = mergeCriteria(baseCriteria, criteria);
  if (submit) {
    validateCompletedSheet({ criteria: merged, globalComment, recommendation });
  }
  const weightedScore = submit ? computeWeightedScore(merged) : ev.weightedScore ?? null;

  ev.criteria = merged;
  ev.globalComment = String(globalComment ?? '');
  ev.recommendation = submit ? recommendation : recommendation || '';
  ev.weightedScore = weightedScore;
  ev.status = submit ? 'submitted' : 'draft';
  ev.locked = Boolean(submit);
  ev.lockedAt = submit ? stamp : null;
  ev.updatedAt = stamp;
  ev.history = [
    ...(ev.history || []),
    {
      date: stamp,
      actor: who.name,
      action: submit ? 'Soumission et verrouillage de la fiche' : 'Brouillon sauvegardé (autosauvegarde)',
      reason: '',
    },
  ];
  getState().evaluations = [...getState().evaluations];

  // Passage à l'étape 7 dès la première soumission
  if (submit && rec.currentStep < 7) {
    const today = todayIso();
    getState().recruitments = getState().recruitments.map((r) =>
      r.id === rec.id
        ? {
            ...r,
            currentStep: 7,
            currentActor: 'Évaluateur interne · Évaluateur opérationnel',
            pendingSince: today,
            updatedAt: today,
          }
        : r,
    );
  }
  if (submit) syncAfterEvaluationChange(ev);

  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_OPERATIONNEL],
    recruitmentId: ev.recruitmentId,
    action: submit
      ? `Soumission et verrouillage de la fiche ${ev.id} — ${ev.candidateName}`
      : `Sauvegarde du brouillon de la fiche ${ev.id} — ${ev.candidateName}`,
    before: `Fiche ${ev.id} (${ev.evaluatorName}) — ${EVALUATION_STATUSES[previousStatus]?.label || previousStatus}`,
    after: submit
      ? `Fiche soumise et verrouillée (grille ${ev.gridVersion}) — note pondérée ${weightedScore}/20 — recommandation : ${recommendation}`
      : `Brouillon enregistré (grille ${ev.gridVersion})`,
  });
  commit();
  return ev;
}

export function amendEvaluationSheet({
  evaluationId,
  reason,
  criteria,
  globalComment,
  recommendation,
  actor,
}) {
  const who = requireRole(actor, 'evaluation.amend');
  const ev = mustFindEvaluation(evaluationId);
  if (ev.evaluatorName !== who.name) {
    throw forbiddenError(`Seul ${ev.evaluatorName} peut amender sa propre fiche d'évaluation.`);
  }
  if (!(ev.status === 'submitted' && ev.locked)) {
    throw stateError("Seule une fiche soumise et verrouillée peut faire l'objet d'une modification tracée.");
  }
  const cleanReason = requireText(
    reason,
    'Le motif de modification d’une fiche verrouillée est obligatoire (modification tracée).',
  );
  const rec = mustFindRec(ev.recruitmentId);
  if (rec.status !== 'progress') {
    throw stateError('Ce recrutement est clôturé : la fiche ne peut plus être amendée.');
  }
  // Règle 10 : une fiche signalée sur une ancienne version de grille est d'abord
  // alignée sur la grille courante (les notes existantes sont conservées par nom de critère).
  const stamp = nowStamp();
  if (ev.flagged && ev.gridVersion !== rec.gridVersion) {
    const migratedFrom = ev.gridVersion;
    const aligned = criteriaFromSkills(getGridSkills(rec)).map((fresh) => {
      const old = (ev.criteria || []).find((c) => c.name === fresh.name);
      return old
        ? { ...fresh, score: old.score ?? null, observation: old.observation || '', evidence: old.evidence || '' }
        : fresh;
    });
    ev.criteria = aligned;
    ev.gridVersion = rec.gridVersion;
    ev.flagged = false;
    ev.flagNote = '';
    ev.history = [
      ...(ev.history || []),
      {
        date: stamp,
        actor: who.name,
        action: `Alignée sur la grille courante ${rec.gridVersion}`,
        reason: `Fiche initialement établie sur ${migratedFrom} avant amendement — saisie conservée, nouveaux critères à compléter par l’amendement`,
      },
    ];
  }
  const merged = mergeCriteria(ev.criteria || [], criteria);
  validateCompletedSheet({ criteria: merged, globalComment, recommendation });
  const beforeWeighted = ev.weightedScore;
  const weightedScore = computeWeightedScore(merged);
  const beforeRec = ev.recommendation;

  ev.criteria = merged;
  ev.globalComment = String(globalComment ?? '');
  ev.recommendation = recommendation;
  ev.weightedScore = weightedScore;
  ev.amendedAt = stamp;
  ev.amendmentCount = (ev.amendmentCount || 0) + 1;
  ev.history = [
    ...(ev.history || []),
    {
      date: stamp,
      actor: who.name,
      action: `Modification tracée après verrouillage (amendement n°${ev.amendmentCount})`,
      reason: cleanReason,
    },
  ];
  getState().evaluations = [...getState().evaluations];
  syncAfterEvaluationChange(ev);
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_OPERATIONNEL],
    recruitmentId: ev.recruitmentId,
    action: `Amendement tracé de la fiche verrouillée ${ev.id} — ${ev.candidateName}`,
    before: `Note pondérée ${beforeWeighted ?? '—'}/20 — recommandation : ${beforeRec || '—'}`,
    after: `Note pondérée ${weightedScore}/20 — recommandation : ${recommendation}. Motif : ${cleanReason}`,
  });
  commit();
  return ev;
}

/* -------------------------------------------------------------------------- */
/* Évaluateur opérationnel — disponibilités, indisponibilités, désistements   */
/* -------------------------------------------------------------------------- */

export function declareAvailability({ date, start, end, type, reason = '', actor }) {
  const who = requireRole(actor, 'availability.declare');
  if (!AVAILABILITY_TYPES.includes(type)) {
    throw validationError('Type de déclaration inconnu.');
  }
  if (!isIsoDate(date)) throw validationError('Renseignez une date valide (AAAA-MM-JJ).');
  if (!isTime(start) || !isTime(end)) throw validationError('Renseignez des heures valides (HH:MM).');
  if (timeToMinutes(start) >= timeToMinutes(end)) {
    throw validationError("L'heure de fin doit être postérieure à l'heure de début.");
  }
  if (date < todayIso()) {
    throw validationError('La date doit être aujourd’hui ou ultérieure.');
  }
  let cleanReason = String(reason || '').trim();
  if (type === 'withdrawal') {
    cleanReason = requireText(reason, 'Un désistement exige un motif obligatoire.');
  } else if (type === 'unavailable') {
    cleanReason = requireText(reason, "Précisez le motif de l'indisponibilité.");
  }
  const snapshot = getState();
  const duplicate = snapshot.availabilities.find(
    (a) =>
      a.evaluatorName === who.name &&
      a.date === date &&
      a.type === type &&
      rangesOverlap(timeToMinutes(start), timeToMinutes(end), timeToMinutes(a.start), timeToMinutes(a.end)),
  );
  if (duplicate) {
    throw stateError(`Une déclaration « ${type} » couvre déjà ce créneau (${duplicate.id}).`);
  }

  const stamp = nowStamp();
  const id = `AVL-${Math.max(0, ...snapshot.availabilities.map((a) => Number(String(a.id).replace(/\D/g, '')) || 0)) + 1}`;
  const availability = {
    id,
    evaluatorName: who.name,
    date,
    start,
    end,
    type,
    reason: cleanReason,
    createdAt: stamp,
  };
  snapshot.availabilities = [availability, ...snapshot.availabilities];

  const conflicts = [];
  if (type === 'withdrawal' || type === 'unavailable') {
    const label = type === 'withdrawal' ? 'désistement' : 'indisponibilité';
    snapshot.interviews = snapshot.interviews.map((item) => {
      if (!ACTIVE_INTERVIEW_STATUSES.includes(item.status)) return item;
      if (!(item.evaluators || []).includes(who.name)) return item;
      if (item.date !== date) return item;
      const iStart = timeToMinutes(item.time);
      const iEnd = iStart + Number(item.durationMinutes || 60);
      if (!rangesOverlap(iStart, iEnd, timeToMinutes(start), timeToMinutes(end))) return item;
      conflicts.push(item);
      return {
        ...item,
        hasConflict: true,
        conflictNote: `${who.name} a déclaré un ${label} le ${date} de ${start} à ${end} : « ${cleanReason} ». ${
          item.candidateReply === 'accepted'
            ? 'Le candidat avait déjà confirmé : désigner un remplaçant ou reprogrammer.'
            : 'Désigner un remplaçant ou reprogrammer le créneau.'
        }`,
        rescheduleProposal:
          'Remplacer l’évaluateur sur le même créneau (si un remplaçant est disponible) ou proposer un nouveau créneau au candidat.',
        history: [
          ...(item.history || []),
          {
            date: stamp,
            actor: who.name,
            from: INTERVIEW_STATUSES[item.status]?.label || item.status,
            to: `Conflit : ${label} de ${who.name} (${start}–${end})`,
            strategy: type === 'withdrawal' ? 'Désistement évaluateur' : 'Indisponibilité évaluateur',
          },
        ],
      };
    });
  }
  getState().interviews = [...snapshot.interviews];
  getState().availabilities = [...snapshot.availabilities];

  const typeLabels = { available: 'disponibilité', unavailable: 'indisponibilité', withdrawal: 'désistement' };
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_OPERATIONNEL],
    recruitmentId: conflicts[0]?.recruitmentId || 'Planning',
    action: `Déclaration de ${typeLabels[type]} le ${date} (${start}–${end})${conflicts.length ? ` — ${conflicts.length} entretien(s) en conflit` : ''}`,
    before: '—',
    after: `${typeLabels[type]} enregistrée${cleanReason ? ` — motif : ${cleanReason}` : ''}${
      conflicts.length ? `. Entretiens marqués en conflit : ${conflicts.map((i) => i.id).join(', ')}` : ''
    }`,
  });
  conflicts.forEach((item) => {
    audit({
      actor: who.name,
      role: ROLE_LABELS[ROLES.EVALUATEUR_OPERATIONNEL],
      recruitmentId: item.recruitmentId,
      action: `Conflit signalé sur l'entretien ${item.id} (${item.candidateName}) suite au ${typeLabels[type]} de ${who.name}`,
      before: `${item.id} — ${INTERVIEW_STATUSES[item.status]?.label || item.status} le ${item.date} à ${item.time}`,
      after: `Conflit à arbitrer : remplaçant à désigner ou reprogrammation (candidat ${item.candidateName}${item.candidateReply === 'accepted' ? ' — avait confirmé' : ''})`,
    });
  });
  commit();
  return { availability, conflicts: conflicts.map((i) => i.id) };
}

/**
 * Permet à l'évaluateur interne d'enregistrer le désistement motivé d'un évaluateur
 * sur un entretien précis, et de marquer l'entretien en conflit à reprogrammer.
 */
export function recordEvaluatorWithdrawal({ interviewId, evaluatorName, reason, actor }) {
  const who = requireRole(actor, 'interview.reschedule');
  const interview = mustFindInterview(interviewId);
  if (!ACTIVE_INTERVIEW_STATUSES.includes(interview.status)) {
    throw stateError('Cet entretien n’est plus actif : aucun désistement à enregistrer.');
  }
  if (!(interview.evaluators || []).includes(evaluatorName)) {
    throw validationError(`${evaluatorName} n’est pas affecté à l’entretien ${interview.id}.`);
  }
  const cleanReason = requireText(
    reason,
    'Un motif explicite est obligatoire pour enregistrer un désistement évaluateur.',
  );

  const stamp = nowStamp();
  const snapshot = getState();
  const start = interview.time;
  const endMinutes = timeToMinutes(interview.time) + Number(interview.durationMinutes || 60);
  const end = `${String(Math.floor(endMinutes / 60) % 24).padStart(2, '0')}:${String(endMinutes % 60).padStart(2, '0')}`;

  const avlId = `AVL-${Math.max(0, ...snapshot.availabilities.map((a) => Number(String(a.id).replace(/\D/g, '')) || 0)) + 1}`;
  const availability = {
    id: avlId,
    evaluatorName,
    date: interview.date,
    start,
    end,
    type: 'withdrawal',
    reason: cleanReason,
    createdAt: stamp,
  };
  snapshot.availabilities = [availability, ...snapshot.availabilities];

  const updated = {
    ...interview,
    hasConflict: true,
    conflictNote: `${evaluatorName} s’est désisté sur le créneau du ${interview.date} (${start}–${end}) : « ${cleanReason} ». ${
      interview.candidateReply === 'accepted'
        ? 'Le candidat avait déjà confirmé : désigner un remplaçant ou reprogrammer.'
        : 'Désigner un remplaçant ou reprogrammer le créneau.'
    }`,
    history: [
      ...(interview.history || []),
      {
        date: stamp,
        actor: who.name,
        from: INTERVIEW_STATUSES[interview.status]?.label || interview.status,
        to: `Conflit : désistement de ${evaluatorName} (${start}–${end})`,
        strategy: `Désistement évaluateur : ${cleanReason}`,
      },
    ],
  };

  snapshot.interviews = snapshot.interviews.map((i) => (i.id === interviewId ? updated : i));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.EVALUATEUR_INTERNE],
    recruitmentId: interview.recruitmentId,
    action: `Désistement de ${evaluatorName} enregistré sur l'entretien ${interview.id} (${interview.candidateName})`,
    before: `${interview.date} ${interview.time} — ${interview.evaluators.join(', ')}`,
    after: `Conflit à reprogrammer — motif : ${cleanReason}`,
  });
  commit();
  return { availability, interview: updated };
}

/**
 * Lien sécurisé à accès limité pour le candidat (confirmation ou proposition de nouveaux créneaux,
 * sans création de compte ni tableau de bord candidat).
 */
export function respondToRsvpToken({ token, reply, note = '' }) {
  const cleanToken = String(token || '').trim();
  if (!cleanToken) {
    throw validationError('Lien de réponse invalide ou manquant.');
  }
  const interview = getState().interviews.find((i) => i.rsvpToken === cleanToken);
  if (!interview) {
    throw validationError('Ce lien de réponse est expiré ou introuvable.');
  }
  if (!['accepted', 'change_requested'].includes(reply)) {
    throw validationError('Réponse invalide.');
  }
  const cleanNote = String(note || '').trim();
  if (reply === 'change_requested' && !cleanNote) {
    throw validationError('Indiquez vos créneaux de disponibilité pour demander un autre horaire.');
  }
  const stamp = nowStamp();
  const nextStatus = reply === 'accepted' ? 'confirmed' : 'change_requested';
  const updated = {
    ...interview,
    status: nextStatus,
    candidateReply: reply,
    candidateNote: cleanNote || interview.candidateNote || '',
    history: [
      ...(interview.history || []),
      {
        date: stamp,
        actor: `${interview.candidateName} (lien RSVP)`,
        from: INTERVIEW_STATUSES[interview.status]?.label || interview.status,
        to: INTERVIEW_STATUSES[nextStatus]?.label || nextStatus,
        strategy:
          reply === 'accepted'
            ? 'Confirmation candidat via lien limité'
            : `Nouvelles disponibilités proposées : ${cleanNote}`,
      },
    ],
  };
  getState().interviews = getState().interviews.map((i) => (i.id === interview.id ? updated : i));
  audit({
    actor: `${interview.candidateName} (lien RSVP)`,
    role: 'Lien limité candidat',
    recruitmentId: interview.recruitmentId,
    action:
      reply === 'accepted'
        ? `Confirmation de l'entretien ${interview.id} via lien sécurisé`
        : `Proposition de nouveaux créneaux pour ${interview.id} via lien sécurisé`,
    before: `${interview.date} ${interview.time}`,
    after:
      reply === 'accepted'
        ? 'Confirmé par le candidat'
        : `Autre créneau demandé : ${cleanNote}`,
  });
  commit();
  return updated;
}
