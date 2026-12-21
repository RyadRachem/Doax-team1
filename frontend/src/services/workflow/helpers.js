import {
  getState,
  pushAudit,
  nextNumericId,
  nowStamp,
  WorkflowError,
} from '../store.js';

/* -------------------------------------------------------------------------- */
/* Contexte d'audit : confirmation humaine d'une proposition IA (règles 13-14) */
/* -------------------------------------------------------------------------- */

let aiConfirmationContext = null;

export function runWithAiConfirmation(confirmedBy, fn) {
  const previous = aiConfirmationContext;
  aiConfirmationContext = { confirmedBy };
  try {
    return fn();
  } finally {
    aiConfirmationContext = previous;
  }
}

export function getAiConfirmationContext() {
  return aiConfirmationContext;
}

/** Journalise une action métier (fusionne le contexte de confirmation IA s'il existe). */
export function audit(entry) {
  const merged = aiConfirmationContext
    ? {
        ...entry,
        confirmedBy: aiConfirmationContext.confirmedBy,
        aiAssisted: true,
        proposedBy: 'Assistant IA',
      }
    : entry;
  return pushAudit(merged);
}

/* -------------------------------------------------------------------------- */
/* Erreurs & validations                                                       */
/* -------------------------------------------------------------------------- */

export function validationError(message) {
  return new WorkflowError(message, 'VALIDATION');
}

export function requireText(value, message) {
  const text = typeof value === 'string' ? value.trim() : '';
  if (!text) throw validationError(message);
  return text;
}

export function forbiddenError(message) {
  return new WorkflowError(message, 'FORBIDDEN');
}

export function stateError(message, code = 'STATE') {
  return new WorkflowError(message, code);
}

/* -------------------------------------------------------------------------- */
/* Accès aux entités                                                           */
/* -------------------------------------------------------------------------- */

export function mustFindRec(id) {
  const rec = getState().recruitments.find((r) => r.id === id);
  if (!rec) throw new WorkflowError(`Recrutement introuvable : ${id}.`, 'NOT_FOUND');
  return rec;
}

export function mustFindCand(id) {
  const cand = getState().candidates.find((c) => c.id === id);
  if (!cand) throw new WorkflowError(`Candidature introuvable : ${id}.`, 'NOT_FOUND');
  return cand;
}

export function mustFindInterview(id) {
  const item = getState().interviews.find((i) => i.id === id);
  if (!item) throw new WorkflowError(`Entretien introuvable : ${id}.`, 'NOT_FOUND');
  return item;
}

export function mustFindEvaluation(id) {
  const item = getState().evaluations.find((e) => e.id === id);
  if (!item) throw new WorkflowError(`Fiche d'évaluation introuvable : ${id}.`, 'NOT_FOUND');
  return item;
}

/* -------------------------------------------------------------------------- */
/* Dates & heures                                                              */
/* -------------------------------------------------------------------------- */

export function timeToMinutes(time) {
  const [h, m] = String(time || '00:00').split(':').map(Number);
  return (Number.isFinite(h) ? h : 0) * 60 + (Number.isFinite(m) ? m : 0);
}

export function addMinutesToTime(time, minutes) {
  const total = timeToMinutes(time) + Number(minutes || 0);
  const h = Math.floor(total / 60) % 24;
  const m = total % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function rangesOverlap(startA, endA, startB, endB) {
  return startA < endB && startB < endA;
}

export function isIsoDate(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(String(value || ''));
}

export function isTime(value) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(value || ''));
}

/** Statuts d'entretien encore « actifs » (occupent un créneau). */
export const ACTIVE_INTERVIEW_STATUSES = ['proposed', 'confirmed', 'change_requested'];

/** Statuts de candidature encore « ouverts » (peuvent encore être écartés). */
export const OPEN_CANDIDATE_STAGES = ['received', 'incomplete', 'review', 'shortlisted'];

/* -------------------------------------------------------------------------- */
/* Structures vides                                                            */
/* -------------------------------------------------------------------------- */

export function emptyPosting() {
  return {
    status: 'none',
    version: null,
    content: { title: '', responsibilities: '', profile: '', terms: '' },
    submittedAt: null,
    submittedBy: null,
    reviewedAt: null,
    reviewedBy: null,
    drhComment: '',
    versions: [],
  };
}

export function emptyStrategy() {
  return {
    status: 'none',
    version: null,
    channels: [],
    summary: '',
    submittedAt: null,
    submittedBy: null,
    reviewedAt: null,
    reviewedBy: null,
    drhComment: '',
    versions: [],
  };
}

export function emptySummary() {
  return {
    status: 'none',
    notes: '',
    compiledAt: null,
    submittedAt: null,
    submittedBy: null,
  };
}

/* -------------------------------------------------------------------------- */
/* Numérotation                                                                */
/* -------------------------------------------------------------------------- */

export function nextRecruitmentId() {
  return nextNumericId(
    'REC-2026-',
    getState().recruitments.map((r) => r.id),
    { start: 48, pad: 3 },
  );
}

export function nextCandidateHistoryId() {
  const ids = getState().candidates.flatMap((c) => (c.history || []).map((h) => h.id));
  return nextNumericId('CH-', ids, { start: 1, pad: 3 });
}

/** Ajoute une entrée en tête de l'historique d'une candidature (règle 11). */
export function pushCandidateHistory(cand, { actor, stage, reason }) {
  const entry = {
    id: nextCandidateHistoryId(),
    date: nowStamp(),
    actor,
    stage: stage || cand.stage,
    reason: reason || '',
  };
  cand.history = [entry, ...(cand.history || [])];
  return entry;
}

/* -------------------------------------------------------------------------- */
/* Compétences & grille                                                        */
/* -------------------------------------------------------------------------- */

export const TIER_VALUES = ['must_have', 'nice_to_have', 'learnable'];

/** Normalise et valide une liste de compétences pondérées (somme ramenée à 100). */
export function normalizeSkills(skills) {
  if (!Array.isArray(skills) || skills.length === 0) {
    throw validationError('Ajoutez au moins une compétence à la grille.');
  }
  const cleaned = skills.map((skill, index) => {
    const name = String(skill?.name || '').trim();
    if (!name) throw validationError(`Compétence n°${index + 1} : le libellé est obligatoire.`);
    const tier = TIER_VALUES.includes(skill?.tier) ? skill.tier : 'nice_to_have';
    const weight = Number(skill?.weight);
    if (!Number.isFinite(weight) || weight <= 0) {
      throw validationError(`Compétence « ${name} » : la pondération doit être un nombre positif.`);
    }
    return { name, tier, weight };
  });
  const names = cleaned.map((s) => s.name.toLowerCase());
  if (new Set(names).size !== names.length) {
    throw validationError('Deux compétences portent le même libellé dans la grille.');
  }
  if (!cleaned.some((s) => s.tier === 'must_have')) {
    throw validationError("La grille doit contenir au moins une compétence « Indispensable à l'arrivée ».");
  }
  // Pondération ramenée à 100 (le dernier élément absorbe l'arrondi)
  const total = cleaned.reduce((sum, s) => sum + s.weight, 0);
  let running = 0;
  const normalized = cleaned.map((s, index) => {
    if (index === cleaned.length - 1) {
      return { ...s, weight: Math.max(1, 100 - running) };
    }
    const w = Math.max(1, Math.round((s.weight / total) * 100));
    running += w;
    return { ...s, weight: w };
  });
  return normalized;
}

/** Retourne les compétences de la version courante de la grille. */
export function getGridSkills(rec) {
  if (!rec) return [];
  const version = (rec.gridVersions || []).find((g) => g.version === rec.gridVersion);
  return version?.skills ?? rec.skills ?? [];
}

export function nextGridVersion(rec, lockGrid) {
  const current = rec.gridVersion;
  if (!current) return lockGrid ? 'v1.0' : 'v0.1';
  const match = String(current).match(/^v(\d+)\.(\d+)/);
  if (!match) return lockGrid ? 'v1.0' : 'v0.1';
  const major = Number(match[1]);
  const minor = Number(match[2]);
  if (lockGrid && major === 0) return 'v1.0';
  return `v${major}.${minor + 1}`;
}

export function criteriaFromSkills(skills) {
  return (skills || []).map((skill) => ({
    name: skill.name,
    weight: skill.weight,
    score: null,
    observation: '',
    evidence: '',
  }));
}

/** Crée une fiche d'évaluation vierge (statut « missing ») à partir de la grille courante. */
export function createEvaluationSheet({ interviewId, rec, cand, evaluatorName, round }) {
  const skills = getGridSkills(rec);
  const sheet = {
    id: nextNumericId(
      'EVAL-',
      getState().evaluations.map((e) => e.id),
      { start: 501, pad: 3 },
    ),
    interviewId,
    recruitmentId: rec.id,
    candidateId: cand.id,
    candidateName: cand.name,
    evaluatorName,
    gridVersion: rec.gridVersion,
    status: 'missing',
    locked: false,
    flagged: false,
    flagNote: '',
    round: round || 1,
    updatedAt: null,
    lockedAt: null,
    criteria: criteriaFromSkills(skills),
    globalComment: '',
    recommendation: '',
    history: [],
  };
  getState().evaluations = [...getState().evaluations, sheet];
  return sheet;
}

/** Un entretien est « couvert » s'il possède au moins une fiche non annulée par évaluateur. */
export function sheetsForInterview(interviewId) {
  return getState().evaluations.filter((e) => e.interviewId === interviewId);
}
