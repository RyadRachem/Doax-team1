import { getState, commit, requireRole, nowStamp, todayIso, addEmailLog } from '../store.js';
import {
  ROLES,
  ROLE_LABELS,
  EMAIL_TEMPLATES,
  REJECTION_REASON_CODES,
} from '../../config/workflow.js';
import {
  audit,
  validationError,
  requireText,
  stateError,
  mustFindRec,
  mustFindCand,
  pushCandidateHistory,
  ACTIVE_INTERVIEW_STATUSES,
  OPEN_CANDIDATE_STAGES,
} from './helpers.js';

/* -------------------------------------------------------------------------- */
/* Helpers internes                                                            */
/* -------------------------------------------------------------------------- */

function assertScreeningOpen(rec, { allowStep6 = true } = {}) {
  if (rec.status !== 'progress') {
    throw stateError("Ce recrutement n'est pas en cours : la présélection est fermée.");
  }
  const maxStep = allowStep6 ? 6 : 5;
  if (rec.currentStep < 5) {
    throw stateError(
      "La présélection des candidatures intervient à l'étape 5, après validation de la stratégie de recherche par la DRH.",
    );
  }
  if (rec.currentStep > maxStep) {
    throw stateError(
      "La phase de présélection est terminée : les candidatures sont engagées en évaluation ou le recrutement est clos.",
    );
  }
}

export function getRejectionCodeLabel(code) {
  return REJECTION_REASON_CODES.find((c) => c.code === code)?.label ?? '';
}

function assertRejectionPayload(rejectionCode, rejectionReason) {
  if (!REJECTION_REASON_CODES.some((c) => c.code === rejectionCode)) {
    throw validationError('Sélectionnez un code de motif de rejet documenté.');
  }
  const cleanReason = requireText(
    rejectionReason,
    'Un motif de rejet rédigé est obligatoire (règle 3 : aucun rejet sans motif documenté).',
  );
  return cleanReason;
}

function applyRejection(cand, rec, { rejectionCode, cleanReason, actor }) {
  cand.stage = 'rejected';
  cand.rejectionCode = rejectionCode;
  cand.rejectionReason = cleanReason;
  pushCandidateHistory(cand, {
    actor,
    stage: 'rejected',
    reason: `Rejet motivé (${rejectionCode} — ${getRejectionCodeLabel(rejectionCode)}) : ${cleanReason}`,
  });
  addEmailLog({
    candidateName: cand.name,
    candidateEmail: cand.email,
    recruitmentId: rec.id,
    recruitmentTitle: rec.title,
    template: 'Réponse négative après présélection',
    subject: `Doxa — Suite à votre candidature (${rec.title})`,
    body: `Bonjour ${cand.name},\n\nNous vous remercions pour l’intérêt porté au poste « ${rec.title} ». Après étude de votre dossier, nous ne poursuivrons pas votre candidature. Motif communiqué : ${cleanReason}.\n\nNous vous souhaitons une pleine réussite dans vos recherches.\n\nCordialement,\nL’équipe recrutement Doxa`,
    trigger: 'Rejet motivé enregistré',
  });
}

/* -------------------------------------------------------------------------- */
/* Présélection — Recruteur (étape 5)                                          */
/* -------------------------------------------------------------------------- */

export function moveCandidateToReview({ candidateId, actor }) {
  const who = requireRole(actor, 'candidate.screen');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  assertScreeningOpen(rec);
  if (cand.stage !== 'received') {
    throw stateError('Seule une candidature « reçue » peut être prise en examen.');
  }
  cand.stage = 'review';
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: 'review',
    reason: 'Dossier complet — pris en examen.',
  });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: rec.id,
    action: `Prise en examen de la candidature de ${cand.name}`,
    before: 'Candidature reçue',
    after: "En cours d'examen",
  });
  commit();
  return cand;
}

export function shortlistCandidate({ candidateId, justification, actor }) {
  const who = requireRole(actor, 'candidate.screen');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  assertScreeningOpen(rec);
  if (cand.stage === 'incomplete') {
    throw stateError(
      'Dossier incomplet : recevez d’abord les pièces manquantes avant de présélectionner cette candidature.',
    );
  }
  if (!['received', 'review'].includes(cand.stage)) {
    throw stateError(
      `Cette candidature ne peut pas être présélectionnée depuis son statut actuel (${cand.stage}).`,
    );
  }
  const cleanJustification = requireText(
    justification,
    'La justification de présélection est obligatoire (preuves au regard de la grille).',
  );
  const before = cand.stage === 'received' ? 'Candidature reçue' : "En cours d'examen";
  cand.stage = 'shortlisted';
  cand.shortlistJustification = cleanJustification;
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: 'shortlisted',
    reason: `Présélectionnée : ${cleanJustification}`,
  });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: rec.id,
    action: `Présélection de la candidature de ${cand.name}`,
    before,
    after: `Présélectionnée — justification : ${cleanJustification}`,
  });
  commit();
  return cand;
}

export function rejectCandidate({ candidateId, rejectionCode, rejectionReason, actor }) {
  const who = requireRole(actor, 'candidate.screen');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  assertScreeningOpen(rec);
  if (!OPEN_CANDIDATE_STAGES.includes(cand.stage)) {
    throw stateError(
      `Cette candidature ne peut plus être écartée par le recruteur (statut actuel : ${cand.stage}). La décision finale relève de l'étape 9.`,
    );
  }
  const cleanReason = assertRejectionPayload(rejectionCode, rejectionReason);
  const previousStage = cand.stage;
  applyRejection(cand, rec, { rejectionCode, cleanReason, actor: who.name });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: rec.id,
    action: `Rejet motivé de la candidature de ${cand.name}`,
    before: previousStage,
    after: `Écartée — code « ${rejectionCode} » (${getRejectionCodeLabel(rejectionCode)}) ; motif : ${cleanReason}. E-mail de réponse négative journalisé.`,
  });
  commit();
  return cand;
}

export function bulkRejectCandidates({ candidateIds, rejectionCode, rejectionReason, actor }) {
  const who = requireRole(actor, 'candidate.screen');
  if (!Array.isArray(candidateIds) || candidateIds.length === 0) {
    throw validationError('Sélectionnez au moins une candidature à écarter.');
  }
  const cleanReason = assertRejectionPayload(rejectionCode, rejectionReason);
  const uniqueIds = [...new Set(candidateIds)];
  const targets = uniqueIds.map((id) => {
    const cand = mustFindCand(id);
    const rec = mustFindRec(cand.recruitmentId);
    assertScreeningOpen(rec);
    if (!OPEN_CANDIDATE_STAGES.includes(cand.stage)) {
      throw stateError(
        `La candidature de ${cand.name} ne peut pas être écartée depuis son statut actuel (${cand.stage}).`,
      );
    }
    return { cand, rec };
  });

  targets.forEach(({ cand, rec }) => {
    const previousStage = cand.stage;
    applyRejection(cand, rec, { rejectionCode, cleanReason, actor: who.name });
    if (!cand.rejectionCode) cand.rejectionCode = rejectionCode;
    // Trace de l'action groupée dans l'historique propre de chaque candidature
    cand.history[0].reason = `Rejet groupé (${previousStage} → écartée) — code « ${rejectionCode} » : ${cleanReason}`;
  });
  getState().candidates = [...getState().candidates];

  const recruitmentId = targets[0].rec.id;
  const allSameRec = targets.every((t) => t.rec.id === recruitmentId);
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: allSameRec ? recruitmentId : 'Présélection',
    action: `Rejet groupé de ${targets.length} candidature(s) — code « ${rejectionCode} »`,
    before: targets.map((t) => `${t.cand.name} (${t.rec.id})`).join(', '),
    after: `${targets.length} candidature(s) écartée(s) avec motif documenté : ${cleanReason}. Un e-mail de réponse négative par candidat est journalisé ; chaque historique de candidature est conservé.`,
  });
  commit();
  return { count: targets.length, names: targets.map((t) => t.cand.name) };
}

export function bulkShortlistCandidates({ candidateIds, justification, actor }) {
  const who = requireRole(actor, 'candidate.screen');
  if (!Array.isArray(candidateIds) || candidateIds.length === 0) {
    throw validationError('Sélectionnez au moins une candidature à présélectionner.');
  }
  const cleanJustification = requireText(
    justification,
    'La justification de présélection est obligatoire (preuves au regard de la grille).',
  );
  const uniqueIds = [...new Set(candidateIds)];
  const targets = uniqueIds.map((id) => {
    const cand = mustFindCand(id);
    const rec = mustFindRec(cand.recruitmentId);
    assertScreeningOpen(rec);
    if (cand.stage === 'incomplete') {
      throw stateError(
        `Dossier incomplet pour ${cand.name} : recevez d’abord les pièces manquantes.`,
      );
    }
    if (!['received', 'review'].includes(cand.stage)) {
      throw stateError(
        `La candidature de ${cand.name} ne peut pas être présélectionnée depuis son statut actuel (${cand.stage}).`,
      );
    }
    return { cand, rec };
  });

  targets.forEach(({ cand }) => {
    const before = cand.stage === 'received' ? 'Candidature reçue' : "En cours d'examen";
    cand.stage = 'shortlisted';
    cand.shortlistJustification = cleanJustification;
    pushCandidateHistory(cand, {
      actor: who.name,
      stage: 'shortlisted',
      reason: `Présélection groupée (${before} → présélectionnée) : ${cleanJustification}`,
    });
  });
  getState().candidates = [...getState().candidates];

  const recruitmentId = targets[0].rec.id;
  const allSameRec = targets.every((t) => t.rec.id === recruitmentId);
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: allSameRec ? recruitmentId : 'Présélection',
    action: `Présélection groupée de ${targets.length} candidature(s)`,
    before: targets.map((t) => `${t.cand.name} (${t.rec.id})`).join(', '),
    after: `${targets.length} candidature(s) présélectionnée(s) — justification : ${cleanJustification}`,
  });
  commit();
  return { count: targets.length, names: targets.map((t) => t.cand.name) };
}

/* -------------------------------------------------------------------------- */
/* Dossiers incomplets & modèles d'e-mails (I1)                                */
/* -------------------------------------------------------------------------- */

export function requestCandidateDocuments({ candidateId, missingDocuments, actor }) {
  const who = requireRole(actor, 'candidate.document_request');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  assertScreeningOpen(rec);
  if (!OPEN_CANDIDATE_STAGES.includes(cand.stage)) {
    throw stateError('Cette candidature est clôturée : aucune pièce ne peut plus être demandée.');
  }
  const documents = cand.documents || [];
  const alreadyMissing = documents.filter((d) => d.status !== 'received').map((d) => d.name);
  const requested = Array.isArray(missingDocuments) && missingDocuments.length > 0
    ? missingDocuments
    : alreadyMissing;
  if (!requested.length) {
    throw validationError('Aucune pièce manquante identifiée pour cette candidature.');
  }
  const names = [...new Set(requested)];
  const updatedDocs = documents.map((d) => ({ ...d }));
  names.forEach((name) => {
    const existing = updatedDocs.find((d) => d.name === name);
    if (existing) existing.status = 'missing';
    else updatedDocs.push({ name, status: 'missing' });
  });
  const previousStage = cand.stage;
  cand.documents = updatedDocs;
  cand.documentsRequestedAt = nowStamp();
  if (['received', 'review'].includes(cand.stage)) cand.stage = 'incomplete';
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: cand.stage,
    reason: `Relance pièces manquantes : ${names.join(', ')}.`,
  });
  addEmailLog({
    candidateName: cand.name,
    candidateEmail: cand.email,
    recruitmentId: rec.id,
    recruitmentTitle: rec.title,
    template: 'Demande de documents complémentaires',
    subject: `Doxa — Pièces manquantes à votre dossier (${rec.title})`,
    body: `Bonjour ${cand.name},\n\nPour poursuivre l’examen de votre candidature au poste « ${rec.title} », merci de nous transmettre les pièces suivantes : ${names.join(', ')}.\n\nCordialement,\nL’équipe recrutement Doxa`,
    trigger: 'Dossier incomplet',
  });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: rec.id,
    action: `Demande de pièces manquantes à ${cand.name} : ${names.join(', ')}`,
    before: previousStage,
    after: `Dossier incomplet — relance journalisée (${names.join(', ')})`,
  });
  commit();
  return cand;
}

export function receiveCandidateDocuments({ candidateId, receivedDocuments, actor }) {
  const who = requireRole(actor, 'candidate.document_receive');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  assertScreeningOpen(rec);
  if (cand.stage === 'rejected' || cand.stage === 'withdrawn') {
    throw stateError('Cette candidature est clôturée.');
  }
  const documents = cand.documents || [];
  const missing = documents.filter((d) => d.status !== 'received').map((d) => d.name);
  if (!missing.length) {
    throw stateError('Toutes les pièces de ce dossier sont déjà reçues.');
  }
  const toReceive =
    !receivedDocuments || receivedDocuments === 'all'
      ? missing
      : receivedDocuments.filter((name) => missing.includes(name));
  if (!toReceive.length) {
    throw validationError('Sélectionnez au moins une pièce reçue.');
  }
  cand.documents = documents.map((d) =>
    toReceive.includes(d.name) ? { ...d, status: 'received', receivedAt: todayIso() } : d,
  );
  const stillMissing = cand.documents.filter((d) => d.status !== 'received').map((d) => d.name);
  const previousStage = cand.stage;
  if (stillMissing.length === 0) {
    cand.documentsRequestedAt = null;
    cand.documentsReceivedAt = todayIso();
    if (cand.stage === 'incomplete') cand.stage = 'review';
    pushCandidateHistory(cand, {
      actor: who.name,
      stage: cand.stage,
      reason: `Dossier complété — pièces reçues : ${toReceive.join(', ')}.`,
    });
  } else {
    pushCandidateHistory(cand, {
      actor: who.name,
      stage: cand.stage,
      reason: `Pièces reçues : ${toReceive.join(', ')}. Toujours manquantes : ${stillMissing.join(', ')}.`,
    });
  }
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: rec.id,
    action: `Réception de pièces pour ${cand.name} : ${toReceive.join(', ')}`,
    before: `${previousStage} — manquantes : ${missing.join(', ')}`,
    after: stillMissing.length
      ? `Dossier toujours incomplet — manquantes : ${stillMissing.join(', ')}`
      : `Dossier complet (${cand.stage === 'review' ? 'en cours d’examen' : cand.stage})`,
  });
  commit();
  return cand;
}

export function sendCandidateEmails({ candidateIds, templateId, subject, body, actor }) {
  const who = requireRole(actor, 'candidate.email');
  if (!Array.isArray(candidateIds) || candidateIds.length === 0) {
    throw validationError('Sélectionnez au moins un destinataire.');
  }
  const template = EMAIL_TEMPLATES.find((t) => t.id === templateId);
  if (!template) throw validationError('Sélectionnez un modèle d’e-mail.');
  const cleanSubject = requireText(subject ?? template.subject, "L'objet de l'e-mail est obligatoire.");
  const cleanBody = requireText(body ?? template.body, "Le corps de l'e-mail est obligatoire.");
  if (templateId === 'reject') {
    throw stateError(
      "Le modèle « Réponse négative » ne peut être envoyé que via l'enregistrement d'un rejet motivé (jamais avant).",
    );
  }
  if (templateId === 'outcome') {
    throw stateError(
      "Le modèle « Issue finale » est généré automatiquement lors de l'enregistrement de la décision finale par la DRH.",
    );
  }
  const targets = [...new Set(candidateIds)].map((id) => mustFindCand(id));
  const logs = targets.map((cand) => {
    const rec = getState().recruitments.find((r) => r.id === cand.recruitmentId);
    return addEmailLog({
      candidateName: cand.name,
      candidateEmail: cand.email,
      recruitmentId: cand.recruitmentId,
      recruitmentTitle: rec?.title ?? '',
      template: template.label,
      subject: cleanSubject,
      body: cleanBody,
      trigger: 'Envoi manuel assisté (modèle)',
    });
  });
  const firstRec = targets[0].recruitmentId;
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId: targets.every((c) => c.recruitmentId === firstRec) ? firstRec : 'Suivi candidats',
    action: `Envoi de ${logs.length} e-mail(s) — modèle « ${template.label} »`,
    before: '—',
    after: `Destinataires : ${targets.map((c) => c.name).join(', ')}. Objet : ${cleanSubject}`,
  });
  commit();
  return logs;
}

/* -------------------------------------------------------------------------- */
/* Transmission de la présélection (étape 5 → 6) et synthèse (étape 8 → 9)    */
/* -------------------------------------------------------------------------- */

export function handoverShortlistToResponsable({ recruitmentId, note = '', actor }) {
  const who = requireRole(actor, 'shortlist.handover');
  const rec = mustFindRec(recruitmentId);
  if (rec.status !== 'progress') {
    throw stateError("Ce recrutement n'est pas en cours.");
  }
  if (rec.currentStep !== 5) {
    throw stateError(
      rec.currentStep < 5
        ? "La présélection n'est possible qu'à l'étape 5 (Réception des candidatures), après validation de la stratégie par la DRH."
        : 'La présélection a déjà été transmise au Responsable et à l’évaluateur interne (étape 6 ou suivante).',
    );
  }
  if (rec.posting?.status !== 'approved' || rec.strategy?.status !== 'accepted' || !rec.gridLocked) {
    throw stateError(
      'Prérequis manquants : offre approuvée, grille verrouillée et stratégie validée par la DRH sont requis.',
    );
  }
  const shortlisted = getState().candidates.filter(
    (c) => c.recruitmentId === recruitmentId && c.stage === 'shortlisted',
  );
  if (shortlisted.length === 0) {
    throw stateError('Présélectionnez au moins une candidature avant de transmettre la liste.');
  }
  const today = todayIso();
  const cleanNote = String(note || '').trim();
  const updated = {
    ...rec,
    currentStep: 6,
    currentActor: 'Responsable · Évaluateur interne',
    shortlistHandedOverAt: today,
    shortlistNote: cleanNote || rec.shortlistNote || '',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === recruitmentId ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId,
    action: `Transmission de la présélection (${shortlisted.length} candidature(s)) au Responsable et à l'évaluateur interne`,
    before: 'Étape 5 — Réception des candidatures (présélection en cours)',
    after: `Étape 6 — Présélection & plan d'évaluation. Candidatures : ${shortlisted.map((c) => c.name).join(', ')}${updated.shortlistNote ? `. Consigne : ${updated.shortlistNote}` : ''}`,
  });
  commit();
  return updated;
}

export function submitComparativeSummary({ recruitmentId, notes, actor }) {
  const who = requireRole(actor, 'synthesis.submit');
  const rec = mustFindRec(recruitmentId);
  if (rec.status !== 'progress') {
    throw stateError('Ce recrutement est clôturé.');
  }
  if (rec.additionalEvaluation?.status === 'requested') {
    throw stateError(
      "Une évaluation complémentaire a été demandée : transmettez la nouvelle synthèse une fois les fiches du tour complémentaire soumises.",
    );
  }
  if (rec.currentStep !== 7 && rec.currentStep !== 8 && !(rec.currentStep === 9 && rec.summary?.status !== 'submitted')) {
    throw stateError(
      "La synthèse comparative se transmet à l'étape 8, une fois les évaluations réalisées.",
    );
  }
  if (rec.summary?.status === 'submitted' && rec.currentStep === 9) {
    throw stateError('La synthèse comparative a déjà été transmise à la DRH.');
  }
  const candidates = getState().candidates.filter((c) => c.recruitmentId === recruitmentId);
  const allSheets = getState().evaluations.filter((e) => e.recruitmentId === recruitmentId);
  // Finalistes : candidats déjà finalistes / évalués, ou candidats en cours d'évaluation ayant au moins une fiche soumise
  const finalists = candidates.filter(
    (c) =>
      ['finalist', 'evaluated'].includes(c.stage) ||
      (c.stage === 'interview' &&
        allSheets.some(
          (e) => e.candidateId === c.id && e.status === 'submitted' && e.locked,
        )),
  );
  if (finalists.length === 0) {
    throw stateError(
      "Aucune candidature évaluée : toutes les fiches des candidats présélectionnés doivent être soumises et verrouillées avant la synthèse.",
    );
  }
  const blocking = [];
  finalists.forEach((cand) => {
    const sheets = getState().evaluations.filter(
      (e) => e.recruitmentId === recruitmentId && e.candidateId === cand.id,
    );
    if (sheets.length === 0) {
      blocking.push(`${cand.name} : aucune fiche d'évaluation`);
      return;
    }
    sheets
      .filter((s) => !(s.status === 'submitted' && s.locked))
      .forEach((s) => {
        blocking.push(`${cand.name} — ${s.evaluatorName} (${s.status})`);
      });
  });
  if (blocking.length > 0) {
    throw stateError(
      `Synthèse impossible : ${blocking.length} fiche(s) d'évaluation non soumise(s) ou non verrouillée(s) — ${blocking.slice(0, 6).join(' ; ')}${blocking.length > 6 ? '…' : ''}.`,
    );
  }
  // Les autres candidatures encore ouvertes ne peuvent pas rester en suspens
  const stragglers = candidates.filter((c) =>
    ['received', 'incomplete', 'review', 'shortlisted', 'interview'].includes(c.stage),
  );
  if (stragglers.length > 0) {
    throw stateError(
      `Synthèse impossible : ${stragglers.length} candidature(s) encore en cours de traitement (${stragglers.slice(0, 4).map((c) => c.name).join(', ')}${stragglers.length > 4 ? '…' : ''}). Présélectionnez, écarter ou planifiez-les avant de transmettre la synthèse.`,
    );
  }

  const stamp = nowStamp();
  const today = todayIso();
  const autoNotes = finalists
    .map((cand) => {
      const sheets = getState().evaluations.filter(
        (e) => e.recruitmentId === recruitmentId && e.candidateId === cand.id && e.status === 'submitted',
      );
      const recs = sheets.map((s) => s.recommendation).filter(Boolean);
      const fav = recs.filter((r) => r === 'favorable').length;
      const res = recs.filter((r) => r === 'reservations').length;
      const unfav = recs.filter((r) => r === 'unfavorable').length;
      return `${cand.name} (${sheets.length} fiche(s) : ${fav} favorable(s), ${res} réserve(s), ${unfav} défavorable(s))`;
    })
    .join(' ; ');
  finalists.forEach((cand) => {
    if (cand.stage !== 'finalist') {
      cand.stage = 'finalist';
      pushCandidateHistory(cand, {
        actor: who.name,
        stage: 'finalist',
        reason: 'Synthèse comparative transmise à la DRH — finaliste.',
      });
    }
  });
  getState().candidates = [...getState().candidates];

  const updated = {
    ...rec,
    summary: {
      status: 'submitted',
      notes: String(notes || '').trim() || autoNotes,
      compiledAt: today,
      submittedAt: stamp,
      submittedBy: who.name,
    },
    additionalEvaluation:
      rec.additionalEvaluation?.status === 'requested'
        ? { ...rec.additionalEvaluation, status: 'completed', completedAt: stamp }
        : rec.additionalEvaluation,
    currentStep: 9,
    status: 'progress',
    currentActor: 'DRH · Responsable',
    pendingSince: today,
    updatedAt: today,
  };
  getState().recruitments = getState().recruitments.map((r) => (r.id === recruitmentId ? updated : r));
  audit({
    actor: who.name,
    role: ROLE_LABELS[ROLES.RECRUTEUR],
    recruitmentId,
    action: `Transmission de la synthèse comparative à la DRH (${finalists.length} finaliste(s))`,
    before: "Étape 7/8 — fiches d'évaluation complètes",
    after: `Étape 9 — Décision finale conjointe. Finalistes : ${autoNotes}`,
  });
  commit();
  return updated;
}

/* -------------------------------------------------------------------------- */
/* Désistement d'un candidat (enregistré par un acteur interne)               */
/* -------------------------------------------------------------------------- */

export function recordCandidateWithdrawal({ candidateId, reason, actor }) {
  const who = requireRole(actor, 'candidate.withdraw');
  const cand = mustFindCand(candidateId);
  const rec = mustFindRec(cand.recruitmentId);
  if (['rejected', 'withdrawn', 'selected', 'not_selected'].includes(cand.stage)) {
    throw stateError('Cette candidature est déjà clôturée : le désistement ne s’applique pas.');
  }
  if (rec.status !== 'progress') {
    throw stateError("Ce recrutement n'est pas en cours.");
  }
  const cleanReason = requireText(reason, 'Le motif du désistement est obligatoire.');
  const previousStage = cand.stage;
  const stamp = nowStamp();
  cand.stage = 'withdrawn';
  cand.rejectionCode = 'withdrawn';
  cand.rejectionReason = cleanReason;
  pushCandidateHistory(cand, {
    actor: who.name,
    stage: 'withdrawn',
    reason: `Désistement enregistré : ${cleanReason}`,
  });

  // Les entretiens actifs du candidat sont annulés : les créneaux sont libérés.
  const cancelled = [];
  getState().interviews = getState().interviews.map((item) => {
    if (item.candidateId !== candidateId || !ACTIVE_INTERVIEW_STATUSES.includes(item.status)) {
      return item;
    }
    cancelled.push(item.id);
    return {
      ...item,
      status: 'cancelled',
      candidateReply: 'withdrawn',
      hasConflict: false,
      conflictNote: '',
      rescheduleProposal: '',
      history: [
        ...(item.history || []),
        {
          date: stamp,
          actor: who.name,
          from: item.status,
          to: 'Annulé — désistement du candidat (créneau libéré)',
          strategy: `Désistement candidat : ${cleanReason}`,
        },
      ],
    };
  });
  getState().candidates = [...getState().candidates];
  audit({
    actor: who.name,
    role: ROLE_LABELS[who.role],
    recruitmentId: rec.id,
    action: `Désistement de ${cand.name} enregistré${cancelled.length ? ` — entretien(s) ${cancelled.join(', ')} annulé(s)` : ''}`,
    before: previousStage,
    after: `Désistée — motif : ${cleanReason}${cancelled.length ? '. Créneaux libérés (planning à ajuster si besoin)' : ''}`,
  });
  commit();
  return cand;
}
