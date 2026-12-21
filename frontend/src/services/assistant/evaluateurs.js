import { ROLES, EVALUATION_STATUSES, INTERVIEW_STATUSES } from '../../config/workflow.js';
import { addDaysIso, todayIso } from '../store.js';
import { findSlotConflicts } from '../workflow/evaluations.js';
import { timeToMinutes } from '../workflow/helpers.js';
import {
  assistantMessage,
  confirmationCard,
  normalizeText,
  includesAny,
  evaluatorProfile,
  buildSkillQuestions,
  gridSkillsOf,
  evidenceForSkill,
} from './core.js';

const ACTIVE_STATUSES = ['proposed', 'confirmed', 'change_requested', 'needs_rescheduling'];

function operationalNames(snapshot) {
  return snapshot.users
    .filter((u) => u.role === ROLES.EVALUATEUR_OPERATIONNEL)
    .map((u) => u.name)
    .filter((name) => Boolean(evaluatorProfile(name)));
}

function profileSkills(name) {
  return evaluatorProfile(name)?.skills ?? [];
}

/** Choisit au plus 2 évaluateurs couvrant le plus de compétences de la grille. */
function chooseEvaluators(names, skills) {
  const remaining = new Set(skills.map((s) => s.name));
  const chosen = [];
  while (remaining.size > 0 && chosen.length < 2) {
    let best = null;
    let bestGain = 0;
    names.forEach((name) => {
      if (chosen.includes(name)) return;
      const gain = profileSkills(name).filter((s) => remaining.has(s)).length;
      if (gain > bestGain) {
        best = name;
        bestGain = gain;
      }
    });
    if (!best) break;
    chosen.push(best);
    profileSkills(best).forEach((s) => remaining.delete(s));
  }
  return chosen;
}

function skillsCoveredBy(names, gridSkills) {
  return gridSkills
    .filter((s) => names.some((n) => profileSkills(n).includes(s.name)))
    .map((s) => s.name);
}

function suggestSlot(snapshot, { gridSkills, candidateId, excludeInterviewId = null, durationMinutes = 60, evaluatorPool = null }) {
  const pool = evaluatorPool || operationalNames(snapshot);
  const chosen = chooseEvaluators(pool, gridSkills);
  const assignedSkills = skillsCoveredBy(chosen, gridSkills);
  const start = todayIso();
  for (let d = 2; d <= 16; d += 1) {
    const date = addDaysIso(start, d);
    for (const time of ['09:30', '10:00', '11:00', '14:00', '15:00']) {
      let conflicts;
      try {
        conflicts = findSlotConflicts({
          date,
          time,
          durationMinutes,
          evaluators: chosen,
          candidateId,
          excludeInterviewId,
        });
      } catch {
        conflicts = [{ message: 'créneau invalide' }];
      }
      if (conflicts.length === 0 && chosen.length > 0) {
        return { date, time, evaluators: chosen, assignedSkills };
      }
    }
  }
  return { date: addDaysIso(start, 3), time: '10:00', evaluators: chosen, assignedSkills, conflict: true };
}

function formatSlot(date, time) {
  return `${date} à ${time}`;
}

/* -------------------------------------------------------------------------- */
/* Évaluateur interne — planification (I4)                                    */
/* -------------------------------------------------------------------------- */

function eligibleForPlanning(snapshot) {
  return snapshot.recruitments
    .filter(
      (r) =>
        r.status === 'progress' &&
        r.gridLocked &&
        (r.currentStep === 6 || r.currentStep === 7),
    )
    .flatMap((rec) =>
      snapshot.candidates
        .filter(
          (c) =>
            c.recruitmentId === rec.id &&
            c.stage === 'shortlisted' &&
            c.responsableOpinion &&
            c.responsableOpinion.decision !== 'unfavorable' &&
            !snapshot.interviews.some(
              (i) => i.candidateId === c.id && i.status !== 'cancelled' && (Number(i.round) || 1) === 1,
            ),
        )
        .map((cand) => ({ rec, cand })),
    );
}

function planningAnswer(snapshot) {
  const recs = snapshot.recruitments.filter(
    (r) => r.status === 'progress' && r.gridLocked && (r.currentStep === 6 || r.currentStep === 7),
  );
  const eligible = eligibleForPlanning(snapshot);
  if (recs.length === 0) {
    return [
      assistantMessage(
        "Aucun recrutement n’est à l’étape 6 ou 7 avec une grille verrouillée : la planification des entretiens s’ouvre après transmission de la présélection par le recruteur (étape 6).",
      ),
    ];
  }
  const waitingOpinion = recs.flatMap((rec) =>
    snapshot.candidates
      .filter(
        (c) =>
          c.recruitmentId === rec.id &&
          c.stage === 'shortlisted' &&
          !snapshot.interviews.some((i) => i.candidateId === c.id && i.status !== 'cancelled') &&
          (!c.responsableOpinion || c.responsableOpinion.decision === 'unfavorable'),
      )
      .map((c) => `${c.name} (${rec.id})`),
  );

  if (eligible.length === 0) {
    const lines = recs.map((rec) => {
      const active = snapshot.interviews.filter((i) => i.recruitmentId === rec.id && i.status !== 'cancelled');
      return `• ${rec.id} — ${rec.title} : ${active.length} entretien(s) actif(s)`;
    });
    return [
      assistantMessage(
        `Aucune candidature présélectionnée en attente de planification.\n${lines.join('\n')}${
          waitingOpinion.length ? `\n\nEn attente d’un avis favorable du Responsable : ${waitingOpinion.join(', ')}.` : ''
        }\n\nPour mémoire, un entretien ne peut être planifié que si l’avis du Responsable sur la présélection est enregistré et non défavorable.`,
      ),
    ];
  }

  const maxCards = 2;
  const targets = eligible.slice(0, maxCards);
  const cards = [];
  const lines = [];
  targets.forEach(({ rec, cand }) => {
    const gridSkills = gridSkillsOf(rec);
    const slot = suggestSlot(snapshot, { gridSkills, candidateId: cand.id });
    const type = rec.gridVersion?.startsWith('v2') || /produit/i.test(rec.title) ? 'Entretien de cadrage produit' : /client|commercial/i.test(rec.title) ? 'Entretien métier & mise en situation' : 'Entretien technique';
    const mustName = gridSkills.find((s) => s.tier === 'must_have')?.name;
    const payload = {
      recruitmentId: rec.id,
      candidateId: cand.id,
      type,
      date: slot.date,
      time: slot.time,
      durationMinutes: 60,
      modality: 'Visioconférence (Teams)',
      location: 'Lien Teams envoyé par courriel',
      whoMeet: `${slot.evaluators.join(' et ')} (évaluateurs opérationnels)`,
      prepare: mustName
        ? `Préparer un exemple concret de mise en œuvre de « ${mustName} » (contexte, actions, résultat).`
        : 'Préparer un exemple concret tiré du parcours du candidat.',
      evaluators: slot.evaluators,
      assignedSkills: slot.assignedSkills,
    };
    const opinion =
      cand.responsableOpinion?.decision === 'reservations' ? 'avis favorable avec réserves' : 'avis favorable';
    lines.push(
      `• ${cand.name} (${rec.id} — ${rec.title}) : ${opinion} du Responsable${cand.responsableOpinion?.comment ? ` (« ${cand.responsableOpinion.comment} »)` : ''}. Créneau proposé le ${formatSlot(slot.date, slot.time)} avec ${slot.evaluators.join(', ')} pour ${slot.assignedSkills.join(', ') || 'les compétences de la grille'}.`,
    );
    cards.push(
      confirmationCard({
        actionType: 'schedule_interview',
        title: `Planifier l’entretien de ${cand.name}`,
        summary: `Entretien ${type} le ${formatSlot(slot.date, slot.time)} (60 min) — ${slot.evaluators.join(' et ')} — compétences assignées : ${slot.assignedSkills.join(', ')}.`,
        payload,
        defaultReason: `Planification proposée : ${cand.name} est présélectionné(e) (${rec.id}) avec ${opinion} du Responsable ; ${slot.evaluators.join(' et ')} sont désignés par compétence et disponibles sur le créneau.`,
        reasonLabel: 'Justification de la planification (modifiable)',
        effects: [
          `L’entretien est créé au statut « Proposé — attente candidat » (tour 1) ; le créneau est réservé après contrôle des disponibilités, désistements et autres entretiens.`,
          `Une fiche d’évaluation « Manquante » est créée pour chaque évaluateur (${slot.evaluators.join(', ')}) à partir de la grille verrouillée ${rec.gridVersion}.`,
          `La candidature passe « Entretien planifié » et une invitation est journalisée (un seul message consolidé pour le candidat).`,
        ],
        affectedItems: [
          `Candidat : ${cand.name} — ${rec.title}`,
          `Créneau : ${formatSlot(slot.date, slot.time)} (60 min)`,
          `Évaluateurs : ${slot.evaluators.join(', ')}`,
          `Compétences assignées : ${slot.assignedSkills.join(', ') || '—'}`,
        ],
      }),
    );
  });

  const extra =
    eligible.length > maxCards
      ? `\n\n${eligible.length - maxCards} autre(s) candidature(s) présélectionnée(s) restent à planifier (relancez-moi après confirmation).`
      : '';
  const waitingText = waitingOpinion.length
    ? `\n\nEn attente d’un avis favorable du Responsable : ${waitingOpinion.join(', ')}.`
    : '';
  return [
    assistantMessage(
      `Plan d’évaluation — ${eligible.length} candidature(s) présélectionnée(s) sans entretien actif :\n${lines.join('\n')}${waitingText}${extra}\n\nRien n’est planifié sans votre confirmation : chaque carte ci-dessous vérifie à nouveau l’absence de conflit au moment de l’enregistrement.`,
    ),
    ...cards,
  ];
}

/* -------------------------------------------------------------------------- */
/* Évaluateur interne — conflits & reprogrammation (I4)                      */
/* -------------------------------------------------------------------------- */

function conflictAnswer(snapshot) {
  const conflicted = snapshot.interviews.filter(
    (i) =>
      ACTIVE_STATUSES.includes(i.status) &&
      (i.hasConflict || ['change_requested', 'needs_rescheduling'].includes(i.status)),
  );
  if (conflicted.length === 0) {
    return [assistantMessage('Aucun conflit ni demande de changement de créneau en attente sur les entretiens actifs.')];
  }
  const messages = [];
  const cards = [];
  conflicted.slice(0, 2).forEach((interview) => {
    const rec = snapshot.recruitments.find((r) => r.id === interview.recruitmentId);
    const duration = Number(interview.durationMinutes) || 60;
    const blocked = (interview.evaluators || []).filter((name) => {
      try {
        return findSlotConflicts({
          date: interview.date,
          time: interview.time,
          durationMinutes: duration,
          evaluators: [name],
          excludeInterviewId: interview.id,
        }).some((c) => c.kind === 'availability' && c.evaluatorName === name);
      } catch {
        return false;
      }
    });
    const pool = operationalNames(snapshot).filter((n) => !interview.evaluators.includes(n));

    if (interview.hasConflict && blocked.length > 0 && interview.candidateReply === 'accepted') {
      const remaining = interview.evaluators.filter((e) => !blocked.includes(e));
      const replacements = chooseEvaluators(
        pool,
        (interview.assignedSkills || []).map((name) => ({ name, tier: 'must_have' })),
      );
      const proposedEvaluators = [...remaining, ...replacements];
      let replacementOk = replacements.length > 0;
      if (replacementOk) {
        try {
          replacementOk =
            findSlotConflicts({
              date: interview.date,
              time: interview.time,
              durationMinutes: duration,
              evaluators: proposedEvaluators,
              candidateId: interview.candidateId,
              excludeInterviewId: interview.id,
            }).length === 0;
        } catch {
          replacementOk = false;
        }
      }
      if (replacementOk) {
        cards.push(
          confirmationCard({
            actionType: 'reschedule_interview',
            title: `Remplacer ${blocked.join(', ')} sur l’entretien ${interview.id}`,
            summary: `Même créneau (${formatSlot(interview.date, interview.time)}) — ${blocked.join(', ')} remplacé par ${replacements.join(', ')}. Le candidat ${interview.candidateName} devra reconfirmer ce créneau.`,
            payload: { interviewId: interview.id, newEvaluators: proposedEvaluators, strategy: 'replace_evaluator' },
            defaultReason: `Remplacement de ${blocked.join(', ')} (désistement / indisponibilité déclaré(e) sur le créneau) par ${replacements.join(', ')} qui couvre les compétences assignées et est disponible sur le même créneau.`,
            reasonLabel: 'Motif de la reprogrammation (obligatoire — tracé)',
            effects: [
              'L’ancien créneau est libéré puis immédiatement réattribué au même horaire avec le nouvel évaluateur.',
              'La fiche vierge de l’évaluateur retiré est supprimée ; une fiche « Manquante » est créée pour le remplaçant.',
              'Le candidat redevient « Proposé — attente candidat » : un seul message consolidé « Modification de créneau » lui est envoyé.',
            ],
            affectedItems: [
              `Entretien ${interview.id} — ${interview.candidateName}${rec ? ` (${rec.title})` : ''}`,
              `Ancien : ${interview.evaluators.join(', ')} → nouveau : ${proposedEvaluators.join(', ')}`,
              `Créneau maintenu : ${formatSlot(interview.date, interview.time)}`,
            ],
          }),
        );
      }
    }

    if (cards.length === 0 || (!interview.hasConflict && interview.candidateReply !== 'accepted')) {
      // Proposition de nouveau créneau sans conflit
      const poolAll = interview.evaluators.filter((e) => !blocked.includes(e));
      const replacementNames =
        poolAll.length === interview.evaluators.length && poolAll.length > 0
          ? interview.evaluators
          : chooseEvaluators(operationalNames(snapshot).filter((n) => !poolAll.includes(n)), (interview.assignedSkills || []).map((name) => ({ name, tier: 'must_have' })));
      const evaluators = [...poolAll, ...replacementNames].filter((v, i, arr) => arr.indexOf(v) === i);
      let best = null;
      const start = todayIso() > interview.date ? todayIso() : interview.date;
      for (let d = 1; d <= 14 && !best; d += 1) {
        const date = addDaysIso(start, d);
        for (const time of ['09:30', '10:00', '11:00', '14:00', '15:00']) {
          if (date === interview.date && time === interview.time) continue;
          try {
            const conflicts = findSlotConflicts({
              date,
              time,
              durationMinutes: duration,
              evaluators: evaluators.length ? evaluators : operationalNames(snapshot),
              candidateId: interview.candidateId,
              excludeInterviewId: interview.id,
            });
            if (conflicts.length === 0) {
              best = { date, time };
              break;
            }
          } catch {
            /* ignore */
          }
        }
      }
      if (best) {
        const targetEvaluators = evaluators.length ? evaluators : operationalNames(snapshot);
        cards.push(
          confirmationCard({
            actionType: 'reschedule_interview',
            title: `Reprogrammer l’entretien ${interview.id} (${interview.candidateName})`,
            summary: `Ancien créneau ${formatSlot(interview.date, interview.time)} libéré → nouveau créneau ${formatSlot(best.date, best.time)} avec ${targetEvaluators.join(', ')}.`,
            payload: {
              interviewId: interview.id,
              newDate: best.date,
              newTime: best.time,
              newEvaluators: targetEvaluators,
              strategy: 'move',
            },
            defaultReason: interview.hasConflict
              ? `Aucun remplaçant disponible sur le créneau initial : reprogrammation de ${interview.candidateName} au ${formatSlot(best.date, best.time)} (créneau vérifié sans conflit avec les disponibilités des évaluateurs).`
              : `Le candidat ${interview.candidateName} a demandé un autre créneau : proposition du ${formatSlot(best.date, best.time)}, vérifiée sans conflit.`,
            reasonLabel: 'Motif de la reprogrammation (obligatoire — tracé)',
            effects: [
              'L’ancien créneau est libéré immédiatement.',
              'Le candidat doit reconfirmer le nouveau créneau (statut « Proposé — attente candidat »).',
              'Un seul message consolidé « Modification de créneau » par candidat est journalisé — jamais un message par évaluateur.',
            ],
            affectedItems: [
              `Entretien ${interview.id} — ${interview.candidateName}${rec ? ` (${rec.title})` : ''}`,
              `Ancien : ${formatSlot(interview.date, interview.time)} → nouveau : ${formatSlot(best.date, best.time)}`,
              `Évaluateurs : ${targetEvaluators.join(', ')}`,
            ],
          }),
        );
      }
    }
  });

  const summary = conflicted
    .slice(0, 4)
    .map((i) => {
      const who =
        i.hasConflict ? `conflit signalé${i.conflictNote ? ` (« ${i.conflictNote.slice(0, 110)}${i.conflictNote.length > 110 ? '…' : ''} »)` : ''}` : INTERVIEW_STATUSES[i.status]?.label;
      return `• ${i.id} — ${i.candidateName} le ${formatSlot(i.date, i.time)} : ${who}${i.candidateReply === 'accepted' ? ' · candidat déjà confirmé' : ''}`;
    })
    .join('\n');
  messages.push(
    assistantMessage(
      `Entretiens à arbitrer (${conflicted.length}) :\n${summary}\n\n${cards.length ? `Je vous propose la reprogrammation la plus sûre ci-dessous. L’ancien créneau est libéré, le candidat redevient « à reconfirmer » et un seul message consolidé lui est envoyé.` : 'Aucune proposition automatique n’a pu être calculée : utilisez le formulaire de reprogrammation du Planning.'}`,
    ),
  );
  return [...messages, ...cards];
}

/* -------------------------------------------------------------------------- */
/* Évaluateur interne — suivi des fiches                                      */
/* -------------------------------------------------------------------------- */

function missingSheetsAnswer(snapshot) {
  const recs = snapshot.recruitments.filter((r) => r.status === 'progress' && [6, 7].includes(r.currentStep));
  const recIds = new Set(recs.map((r) => r.id));
  const pending = snapshot.evaluations.filter((e) => recIds.has(e.recruitmentId) && e.status !== 'submitted');
  if (pending.length === 0) {
    return [
      assistantMessage(
        'Toutes les fiches d’évaluation des recrutements en phase d’évaluation sont soumises et verrouillées : la synthèse comparative peut être transmise par le recruteur.',
      ),
    ];
  }
  const byEvaluator = {};
  pending.forEach((e) => {
    byEvaluator[e.evaluatorName] = byEvaluator[e.evaluatorName] || [];
    byEvaluator[e.evaluatorName].push(e);
  });
  const lines = Object.entries(byEvaluator).map(([name, items]) => {
    const detail = items
      .map((e) => `${e.candidateName} — fiche ${e.id} (${EVALUATION_STATUSES[e.status]?.label || e.status}${e.updatedAt ? `, ${e.updatedAt}` : ''}${e.remindedAt ? `, relancée ${e.remindedAt} ×${e.reminderCount || 1}` : ''})`)
      .join(' ; ');
    return `• ${name} (${items.length} fiche(s)) : ${detail}`;
  });
  const reminded = pending.filter((e) => e.remindedAt).length;
  return [
    assistantMessage(
      `Fiches d’évaluation manquantes ou en brouillon (${pending.length}) :\n${lines.join('\n')}\n\nRelances déjà envoyées : ${reminded}/${pending.length}. Depuis « Suivi des évaluations », relancez en un clic les évaluateurs concernés (chaque relance est tracée) ou clôturez la phase lorsque toutes les fiches sont soumises et verrouillées.`,
    ),
  ];
}

export function handleInternePrompt({ prompt, snapshot }) {
  const p = normalizeText(prompt);
  if (includesAny(p, ['conflit', 'desistement', 'désistement', 'reprogram', 'remplac', 'changement', 'mouvement', 'autre creneau', 'autre créneau'])) {
    return conflictAnswer(snapshot);
  }
  if (includesAny(p, ['fiche', 'manquant', 'relance', 'suivi', 'oubl', 'en retard'])) {
    return missingSheetsAnswer(snapshot);
  }
  if (includesAny(p, ['organis', 'planifi', 'planning', 'programme', 'proposer un entretien', 'plan d', 'calendrier'])) {
    return planningAnswer(snapshot);
  }
  const waiting = eligibleForPlanning(snapshot).length;
  return [
    assistantMessage(
      `Je suis l’assistant de l’Évaluateur interne. Je peux :\n` +
        `• organiser les entretiens des candidats présélectionnés : choix des évaluateurs par compétence (profils et charge), créneau sans conflit (disponibilités, désistements, autres entretiens) et proposition à confirmer ;\n` +
        `• proposer une reprogrammation après un désistement ou une indisponibilité (remplacement sur le même créneau, ancien créneau libéré, un seul message consolidé au candidat) ;\n` +
        `• lister les fiches d’évaluation manquantes ou en brouillon et celles déjà relancées.\n\n` +
        `Exemples : « Organiser les entretiens des candidats présélectionnés », « Proposer une reprogrammation après un désistement », « Quelles fiches d’évaluation sont manquantes ? »\n\n` +
        `Je ne planifie ni ne reprogramme sans votre confirmation ; aucune fiche n’est soumise à votre place.${waiting ? ` ${waiting} candidature(s) présélectionnée(s) attendent une planification.` : ''}`,
    ),
  ];
}

/* -------------------------------------------------------------------------- */
/* Évaluateur opérationnel — préparation & disponibilités                     */
/* -------------------------------------------------------------------------- */

function availableSlotLabel(interview) {
  const start = timeToMinutes(interview.time);
  const end = start + (Number(interview.durationMinutes) || 60);
  const hh = String(Math.floor(end / 60) % 24).padStart(2, '0');
  const mm = String(end % 60).padStart(2, '0');
  return `${hh}:${mm}`;
}

function availabilityAnswer({ snapshot, who }) {
  const mine = snapshot.availabilities.filter((a) => a.evaluatorName === who.name);
  const upcoming = mine.filter((a) => a.date >= todayIso()).sort((a, b) => a.date.localeCompare(b.date));
  const labels = { available: 'Disponible', unavailable: 'Indisponible', withdrawal: 'Désistement' };
  const lines = upcoming.length
    ? upcoming.map((a) => `• ${a.date} de ${a.start} à ${a.end} — ${labels[a.type] || a.type}${a.reason ? ` (« ${a.reason} »)` : ''}`).join('\n')
    : '• Aucune déclaration à venir.';
  return [
    assistantMessage(
      `Déclarations de disponibilité à venir :\n${lines}\n\nComment déclarer un désistement ou une indisponibilité :\n1. Ouvrez « Mes disponibilités ».\n2. Choisissez le type : Disponible, Indisponible ou Désistement.\n3. Renseignez la date, l’heure de début et l’heure de fin.\n4. Indiquez un motif : il est obligatoire pour une indisponibilité et un désistement (tracé dans l’audit et l’historique de l’entretien).\n5. Confirmez : si un entretien auquel vous êtes assigné tombe sur ce créneau, il est automatiquement signalé en conflit (« À arbitrer ») et l’Évaluateur interne est alerté pour désigner un remplaçant ou reprogrammer. Si le candidat avait déjà confirmé, il devra reconfirmer le nouveau créneau.`,
    ),
  ];
}

function prepText({ snapshot, who, interview }) {
  const rec = snapshot.recruitments.find((r) => r.id === interview.recruitmentId);
  const cand = snapshot.candidates.find((c) => c.id === interview.candidateId);
  const sheet = snapshot.evaluations.find((e) => e.interviewId === interview.id && e.evaluatorName === who.name);
  const status = INTERVIEW_STATUSES[interview.status]?.label || interview.status;
  const lines = [];
  lines.push(
    `Préparation de l’entretien ${interview.id} — ${interview.candidateName}${rec ? ` · ${rec.title}` : ''}\n` +
      `Date : ${formatSlot(interview.date, interview.time)} (fin ~${availableSlotLabel(interview)}, ${interview.durationMinutes || 60} min) · ${interview.type || 'Entretien'}\n` +
      `Modalité : ${interview.modality || '—'}${interview.location ? ` — ${interview.location}` : ''}\n` +
      `Statut : ${status}${interview.round > 1 ? ` · tour complémentaire n°${interview.round}` : ''} · qui rencontre : ${interview.whoMeet || (interview.evaluators || []).join(', ')}`,
  );
  if (interview.hasConflict) {
    lines.push(
      `\n⚠ Conflit signalé sur ce créneau : ${interview.conflictNote || 'un évaluateur est indisponible ou s’est désisté.'}\nAction à prévoir : ${interview.rescheduleProposal || 'désigner un remplaçant ou reprogrammer le créneau.'} Contactez l’Évaluateur interne avant de préparer votre grille.`,
    );
  }
  if (interview.candidateReply === 'change_requested' || interview.status === 'change_requested') {
    lines.push('\nℹ Le candidat a demandé un autre créneau : la reprogrammation est en cours de traitement par l’Évaluateur interne.');
  }
  if (interview.prepare) lines.push(`\nConsigne de préparation : ${interview.prepare}`);
  const assigned = interview.assignedSkills || [];
  lines.push(`\nCompétences qui vous sont attribuées (${assigned.length}) — vos questions portent uniquement sur celles-ci :`);
  assigned.forEach((skill) => {
    const { questions, look } = buildSkillQuestions(skill);
    const evidence = cand ? evidenceForSkill(cand, skill) : null;
    lines.push(`\n▪ ${skill}${evidence ? ` — preuve déclarée au CV : ${evidence}` : ''}`);
    questions.forEach((q, i) => lines.push(`   Q${i + 1}. ${q}`));
    lines.push(`   À observer : ${look}`);
  });
  lines.push(
    `\nÉvaluation : votre fiche ${sheet ? `${sheet.id} (${EVALUATION_STATUSES[sheet.status]?.label || sheet.status})` : ''} se remplit dans « Mes évaluations » à partir de la grille verrouillée : note /20 et observation obligatoires par compétence, Recommandation finale et appréciation générale obligatoires avant soumission. Après soumission, la fiche est verrouillée : toute correction ultérieure exige un motif tracé (amendement).`,
  );
  lines.push(
    `\nAccès limité : vous ne voyez que les entretiens qui vous sont assignés ; cet accès prend fin avec l’affectation ou la délégation.`,
  );
  return lines.join('\n');
}

export function handleOperationnelPrompt({ prompt, snapshot, who }) {
  const p = ` ${normalizeText(prompt)} `;
  const myInterviews = snapshot.interviews.filter((i) => (i.evaluators || []).includes(who.name));
  const activeMine = myInterviews
    .filter((i) => ACTIVE_STATUSES.includes(i.status) && i.date >= todayIso())
    .sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`));

  // Hors périmètre : un autre évaluateur ou des entretiens non assignés
  const others = snapshot.users
    .filter((u) => u.role === ROLES.EVALUATEUR_OPERATIONNEL && u.name !== who.name)
    .map((u) => normalizeText(u.name));
  const mentionsOther = others.some((name) => {
    const [first, last] = name.split(' ');
    return p.includes(` ${first} `) || (last && last.length > 3 && p.includes(last));
  });
  const globalAsk = includesAny(p, ['tous les entretiens', 'toutes les fiches', 'tous les candidats', 'tous les evaluateurs', 'tous les évaluateurs', 'planning global', 'autres candidats', 'autre evaluateur', 'autre évaluateur', 'toutes les evaluations', 'toutes les évaluations']);
  if (mentionsOther || globalAsk) {
    return [
      assistantMessage(
        `Accès limité à vos entretiens : je ne peux pas vous montrer les entretiens, fiches ou candidats d’un autre évaluateur ni le planning global. Vous n’accédez qu’aux entretiens qui vous sont assignés (${activeMine.length} entretien(s) actif(s) vous concernant), et cet accès prend fin avec l’affectation ou la délégation.`,
      ),
    ];
  }

  // Mention d'un candidat précis non assigné
  let mentionedCand = null;
  snapshot.candidates.forEach((c) => {
    if (p.includes(` ${normalizeText(c.name)} `)) mentionedCand = c;
  });
  if (mentionedCand && !myInterviews.some((i) => i.candidateId === mentionedCand.id)) {
    return [
      assistantMessage(
        `Le dossier de ${mentionedCand.name} ne vous est pas assigné : je ne peux ni le préparer ni vous en montrer le contenu. Seuls les entretiens sur lesquels vous êtes désigné(e) évaluateur sont accessibles depuis « Mes entretiens ».`,
      ),
    ];
  }

  if (includesAny(p, ['desistement', 'désistement', 'indisponib', 'disponibilit', 'declarer', 'déclarer', 'comment declarer', 'comment déclarer'])) {
    return availabilityAnswer({ snapshot, who });
  }

  let target = mentionedCand
    ? [...myInterviews]
        .filter((i) => i.candidateId === mentionedCand.id && ACTIVE_STATUSES.includes(i.status))
        .sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`))[0] ||
      [...myInterviews]
        .filter((i) => i.candidateId === mentionedCand.id)
        .sort((a, b) => `${b.date} ${b.time}`.localeCompare(`${a.date} ${a.time}`))[0]
    : activeMine[0];

  if (!target) {
    return [
      assistantMessage(
        `Aucun entretien ne vous est assigné pour le moment. Dès qu’un entretien vous est attribué par l’Évaluateur interne, vous le retrouvez dans « Mes entretiens » et je peux vous aider à le préparer (questions limitées aux compétences qui vous sont assignées).`,
      ),
    ];
  }

  return [
    assistantMessage(prepText({ snapshot, who, interview: target })),
    assistantMessage(
      `Rappel : préparez vos exemples et observations pour les compétences attribuées ; les notes et observations se saisissent dans « Mes évaluations ». Je ne saisis, ne soumets et ne modifie aucune fiche à votre place.`,
    ),
  ];
}
