import { FINAL_DECISION_STATUSES } from '../workflow/requests.js';
import { NO_CANDIDATE, daysBetween } from '../../config/workflow.js';
import { assistantMessage, normalizeText, includesAny } from './core.js';

/* -------------------------------------------------------------------------- */
/* Agrégation des évaluations soumises                                        */
/* -------------------------------------------------------------------------- */

export function sheetScore(ev) {
  if (!ev || ev.status !== 'submitted') return null;
  if (ev.weightedScore !== null && ev.weightedScore !== undefined && Number.isFinite(Number(ev.weightedScore))) {
    return Number(ev.weightedScore);
  }
  const criteria = ev.criteria || [];
  const totalWeight = criteria.reduce((s, c) => s + (Number(c.weight) || 0), 0) || 100;
  const total = criteria.reduce((s, c) => s + (Number(c.score) || 0) * (Number(c.weight) || 0), 0);
  return Math.round((total / totalWeight) * 10) / 10;
}

const RECO_LABELS = { favorable: 'favorable', reservations: 'réservations', unfavorable: 'défavorable' };

export function aggregateCandidate(snapshot, cand) {
  const sheets = snapshot.evaluations.filter(
    (e) => e.candidateId === cand.id && e.recruitmentId === cand.recruitmentId && e.status === 'submitted',
  );
  const evaluators = sheets.map((s) => ({
    name: s.evaluatorName,
    score: sheetScore(s),
    recommendation: s.recommendation,
    globalComment: s.globalComment,
    id: s.id,
  }));
  const avg =
    evaluators.length > 0
      ? Math.round((evaluators.reduce((s, e) => s + (e.score ?? 0), 0) / evaluators.length) * 10) / 10
      : null;
  const skills = [];
  const names = [];
  sheets.forEach((s) =>
    (s.criteria || []).forEach((c) => {
      if (!names.includes(c.name)) names.push(c.name);
    }),
  );
  names.forEach((name) => {
    const marks = sheets
      .map((s) => ({ evaluator: s.evaluatorName, score: s.criteria.find((c) => c.name === name)?.score }))
      .filter((m) => m.score !== null && m.score !== undefined);
    if (marks.length === 0) return;
    const values = marks.map((m) => Number(m.score));
    const spread = Math.max(...values) - Math.min(...values);
    skills.push({
      name,
      marks,
      average: Math.round((values.reduce((a, b) => a + b, 0) / values.length) * 10) / 10,
      spread,
      divergent: spread >= 4,
    });
  });
  const counts = { favorable: 0, reservations: 0, unfavorable: 0 };
  evaluators.forEach((e) => {
    if (counts[e.recommendation] !== undefined) counts[e.recommendation] += 1;
  });
  return { cand, sheets, evaluators, avg, skills, counts };
}

function decisionWorkspaces(snapshot) {
  return snapshot.recruitments.filter(
    (r) =>
      r.status === 'progress' &&
      r.currentStep === 9 &&
      r.summary?.status === 'submitted' &&
      r.finalDecision?.status !== 'recorded',
  );
}

function resolveChoice(snapshot, choice) {
  if (!choice) return 'aucun vote';
  if (choice === NO_CANDIDATE) return '« Aucun candidat retenu »';
  return snapshot.candidates.find((c) => c.id === choice)?.name ?? choice;
}

const NEXT_ACTION = {
  idle: 'aucun vote enregistré : la DRH doit proposer un choix (ou « aucun candidat retenu ») au Responsable.',
  waiting_drh:
    'seul le Responsable s’est prononcé : la DRH doit proposer un choix (elle peut suivre l’avis du Responsable ou proposer un autre finaliste).',
  waiting_responsable:
    'la DRH a proposé un choix : le Responsable doit approuver cette proposition ou motiver un autre choix.',
  agreed: 'accord conjoint DRH + Responsable : la DRH peut enregistrer la décision finale (seule habilitée).',
  disagreement:
    'désaccord entre la DRH et le Responsable : aucune décision ne peut être enregistrée ; la DRH doit proposer un choix consensuel ou demander une évaluation complémentaire (retour étape 6, historique conservé).',
};

function workspaceBlock(snapshot, rec, { detailed = false } = {}) {
  const fd = rec.finalDecision || {};
  const status = fd.status || 'idle';
  const finalists = snapshot.candidates.filter(
    (c) => c.recruitmentId === rec.id && ['finalist', 'evaluated'].includes(c.stage),
  );
  const blocks = finalists.map((cand) => {
    const agg = aggregateCandidate(snapshot, cand);
    const reco = `favorable ${agg.counts.favorable} / réservations ${agg.counts.reservations} / défavorable ${agg.counts.unfavorable}`;
    const evalLines = agg.evaluators
      .map((e) => `${e.name} : ${e.score}/20 (${RECO_LABELS[e.recommendation] || e.recommendation})`)
      .join(' ; ');
    const divergences = agg.skills.filter((s) => s.divergent);
    let line = `• ${cand.name} — moyenne ${agg.avg ?? '—'}/20 · avis : ${reco}${evalLines ? ` · ${evalLines}` : ''}`;
    if (divergences.length > 0) {
      line += `\n   Écart d’évaluation à arbitrer : ${divergences
        .map((s) => `${s.name} (${s.marks.map((m) => `${m.evaluator.split(' ')[0]} ${m.score}`).join(' vs ')} — écart ${s.spread} pts)`)
        .join(' ; ')}`;
    }
    if (detailed) {
      line += `\n   ${agg.skills.map((s) => `${s.name} : ${s.average}/20`).join(' · ')}`;
    }
    return line;
  });
  const summaryNote = rec.summary?.notes ? `\n   Synthèse recruteur : ${rec.summary.notes}` : '';
  return (
    `Dossier ${rec.id} — ${rec.title} (${rec.department})\n` +
    `   ${blocks.join('\n')}${summaryNote}\n` +
    `   Votes — DRH : ${fd.drhVote ? resolveChoice(snapshot, fd.drhVote) : 'en attente'}${fd.drhNote ? ` (« ${fd.drhNote} »)` : ''} · Responsable : ${
      fd.responsableVote ? resolveChoice(snapshot, fd.responsableVote) : 'en attente'
    }${fd.responsableNote ? ` (« ${fd.responsableNote} »)` : ''}\n` +
    `   État : ${FINAL_DECISION_STATUSES[status]?.label || status}. Prochaine action : ${NEXT_ACTION[status] || ''}`
  );
}

/* -------------------------------------------------------------------------- */
/* Briefing & comparaison des avis (I5)                                       */
/* -------------------------------------------------------------------------- */

function hasDivergence(snapshot, rec) {
  return snapshot.candidates
    .filter((c) => c.recruitmentId === rec.id && ['finalist', 'evaluated'].includes(c.stage))
    .some((c) => aggregateCandidate(snapshot, c).skills.some((s) => s.divergent));
}

function briefingAnswer(snapshot, { focus = 'briefing' } = {}) {
  const recs = decisionWorkspaces(snapshot);
  if (recs.length === 0) {
    return [
      assistantMessage(
        "Aucune décision finale n’est en attente d’accord conjoint : toutes les décisions transmises à l’étape 9 ont été enregistrées ou aucune synthèse n’a encore été soumise par le recruteur.",
      ),
    ];
  }
  const parts = recs.map((rec) => workspaceBlock(snapshot, rec, { detailed: focus === 'compare' }));
  const divergentRecs = recs.filter((rec) => hasDivergence(snapshot, rec));
  let text;
  if (focus === 'compare') {
    text =
      `Comparaison des avis d’évaluation sur les finalistes (évaluations soumises et verrouillées) :\n\n${parts.join('\n\n')}\n\n` +
      (divergentRecs.length
        ? `Points de divergence à trancher en priorité : ${divergentRecs.map((r) => `${r.id} (${r.title}) — écarts ≥ 4 points entre évaluateurs signalés ci-dessus)`).join(' ; ')}. Des écarts persistants peuvent justifier une évaluation complémentaire (retour étape 6, historique conservé) plutôt qu’un choix précipité.`
        : 'Les évaluateurs convergent sur les finalistes : l’écart entre leurs notes est inférieur à 4 points partout.') +
      `\n\nJe ne vote pas et je n’enregistre aucune décision : la proposition appartient à la DRH, l’approbation au Responsable, puis l’enregistrement officiel à la DRH.`;
  } else {
    text =
      `Briefing pour la décision finale conjointe (étape 9) :\n\n${parts.join('\n\n')}\n\n` +
      `Rappels — règle 4 : la décision finale exige l’accord conjoint DRH + Responsable ; règle 5 : « aucun candidat retenu » est une décision valide ; règle 7 : une évaluation complémentaire renvoie à l’étape 6 en conservant tout l’historique ; règle 14 : je ne peux ni voter, ni enregistrer, ni confirmer à la place d’un humain.`;
  }
  return [assistantMessage(text)];
}

/* -------------------------------------------------------------------------- */
/* Files d’attente & vieillissement                                           */
/* -------------------------------------------------------------------------- */

export function buildAgeingQueues(snapshot) {
  const queues = [];
  snapshot.recruitments.forEach((rec) => {
    const days = daysBetween(rec.pendingSince);
    const push = (queue, waitingOn) => queues.push({ id: rec.id, title: rec.title, queue, days, waitingOn });
    if (rec.status === 'waiting' && rec.currentStep === 2) push('Demandes à examiner', 'DRH');
    if (rec.status === 'progress' && rec.posting?.status === 'waiting') push('Offres à valider', 'DRH');
    if (rec.status === 'progress' && rec.strategy?.status === 'waiting') push('Stratégies à valider', 'DRH');
    if (rec.status === 'progress' && rec.currentStep === 9 && rec.summary?.status === 'submitted') {
      const fd = rec.finalDecision || {};
      if (!fd.drhVote) push('Décisions finales — proposition DRH attendue', 'DRH');
      else if (!fd.responsableVote) push('Décisions finales — approbation Responsable attendue', 'Responsable');
      else if (fd.status === 'disagreement') push('Décisions finales — désaccord à arbitrer', 'DRH · Responsable');
      else if (fd.status === 'agreed') push('Décisions finales — enregistrement DRH attendu', 'DRH');
    }
    if (rec.status === 'returned') push('Demandes retournées — correction Responsable attendue', 'Responsable');
  });
  // Fiches d'évaluation manquantes ou en brouillon sur les recrutements en cours d'évaluation
  snapshot.recruitments
    .filter((r) => r.status === 'progress' && r.currentStep === 7)
    .forEach((rec) => {
      const pendingSheets = snapshot.evaluations.filter(
        (e) => e.recruitmentId === rec.id && e.status !== 'submitted',
      );
      if (pendingSheets.length > 0) {
        queues.push({
          id: rec.id,
          title: `${rec.title} — ${pendingSheets.length} fiche(s) d’évaluation non soumise(s)`,
          queue: 'Évaluations à compléter',
          days: daysBetween(rec.pendingSince),
          waitingOn: 'Évaluateur opérationnel (suivi : Évaluateur interne)',
        });
      }
    });
  queues.sort((a, b) => b.days - a.days);
  return queues;
}

function ageingAnswer(snapshot) {
  const queues = buildAgeingQueues(snapshot);
  if (queues.length === 0) {
    return [assistantMessage('Aucune file d’attente : tous les dossiers ont été traités dans les délais.')];
  }
  const lines = queues.map((q) => {
    const level = q.days >= 7 ? '🔴 critique' : q.days >= 4 ? '🟠 à surveiller' : '🟢 dans les délais';
    return `• ${q.id} — ${q.title} : ${q.queue} · en attente depuis ${q.days} j (${level}) · attendu de : ${q.waitingOn}`;
  });
  const late = queues.filter((q) => q.days >= 4).length;
  return [
    assistantMessage(
      `Files d’attente et vieillissement (${queues.length} dossier(s), dont ${late} à surveiller ou critique) :\n${lines.join('\n')}\n\nLes dossiers sont classés du plus ancien au plus récent. Les demandes retournées pour précisions ne sont pas des refus : elles attendent une correction du Responsable.`,
    ),
  ];
}

export function handleDrhPrompt({ prompt, snapshot }) {
  const p = normalizeText(prompt);
  if (includesAny(p, ['retard', 'vieill', 'file', 'attente', 'priorit', 'urgent', 'quel dossier', 'quels dossiers'])) {
    return ageingAnswer(snapshot);
  }
  if (includesAny(p, ['compare', 'comparaison', 'avis', 'divergence', 'ecart', 'écart', 'finaliste', 'confronte'])) {
    return briefingAnswer(snapshot, { focus: 'compare' });
  }
  if (includesAny(p, ['briefing', 'decision', 'décision', 'finale', 'prepare', 'prépare', 'arbitr', 'synthèse', 'synthese'])) {
    return briefingAnswer(snapshot, { focus: 'briefing' });
  }
  return [
    assistantMessage(
      `Je suis l’assistant de la DRH. Je peux :\n` +
        `• préparer votre briefing de décision finale (étape 9) : synthèse des évaluations, votes DRH / Responsable, prochaine action requise ;\n` +
        `• comparer les avis des évaluateurs sur les finalistes et signaler les écarts ≥ 4 points à arbitrer ;\n` +
        `• lister les files d’attente et leur vieillissement (demandes à examiner, offres et stratégies à valider, décisions, fiches manquantes).\n\n` +
        `Exemples : « Prépare mon briefing de décision finale », « Compare les avis sur les finalistes », « Quels dossiers sont en retard ? »\n\n` +
        `Garde-fous : je n’approuve jamais une demande, une offre ou une stratégie, je ne vote pas, je n’enregistre aucune décision et je ne demande pas d’évaluation complémentaire à votre place.`,
    ),
  ];
}
