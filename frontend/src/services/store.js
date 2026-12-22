import { useSyncExternalStore } from 'react';
import {
  INITIAL_ASSIGNMENTS,
  INITIAL_AUDIT_HISTORY,
  INITIAL_AVAILABILITIES,
  INITIAL_CANDIDATES,
  INITIAL_COMMENTS,
  INITIAL_DELEGATIONS,
  INITIAL_EMAIL_LOGS,
  INITIAL_EVALUATION_SHEETS,
  INITIAL_INTERVIEWS,
  INITIAL_RECRUITMENTS,
} from '../data/mockRecruitmentData.js';
import { MOCK_USERS } from '../data/mockUsers.js';
import { PERMISSIONS, ROLE_LABELS, canRole } from '../config/workflow.js';
import { demo } from './agentApi.js';

const STORAGE_KEY = 'recrutia_workflow_state_v3';
const listeners = new Set();

export class WorkflowError extends Error {
  constructor(message, code = 'WORKFLOW') {
    super(message);
    this.name = 'WorkflowError';
    this.code = code;
  }
}

function emptyState() {
  return {
    recruitments: [], candidates: [], interviews: [], evaluations: [], availabilities: [], emailLogs: [],
    auditHistory: [], delegations: [], assignments: [], comments: [], users: [],
  };
}

function createInitialState() {
  // Live mode: nothing from the demo seed. Everything comes from the backend (services/live).
  if (!demo) return emptyState();
  return {
    recruitments: structuredClone(INITIAL_RECRUITMENTS),
    candidates: structuredClone(INITIAL_CANDIDATES),
    interviews: structuredClone(INITIAL_INTERVIEWS),
    evaluations: structuredClone(INITIAL_EVALUATION_SHEETS),
    availabilities: structuredClone(INITIAL_AVAILABILITIES),
    emailLogs: structuredClone(INITIAL_EMAIL_LOGS),
    auditHistory: structuredClone(INITIAL_AUDIT_HISTORY),
    delegations: structuredClone(INITIAL_DELEGATIONS),
    assignments: structuredClone(INITIAL_ASSIGNMENTS),
    comments: structuredClone(INITIAL_COMMENTS),
    users: structuredClone(MOCK_USERS),
  };
}

function loadPersistedState() {
  if (!demo) return emptyState();
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return createInitialState();
    }
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return createInitialState();
    const parsed = JSON.parse(raw);
    if (!parsed || !Array.isArray(parsed.recruitments) || !Array.isArray(parsed.candidates)) {
      return createInitialState();
    }
    return { ...createInitialState(), ...parsed };
  } catch {
    return createInitialState();
  }
}

const state = loadPersistedState();

export function getState() {
  return state;
}

export function persistState() {
  if (!demo) return; // live data is never cached in the browser
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    }
  } catch {
    // Ignore storage quota errors
  }
}

function buildSnapshot() {
  return {
    recruitments: [...state.recruitments],
    candidates: [...state.candidates],
    interviews: [...state.interviews],
    evaluations: [...state.evaluations],
    availabilities: [...state.availabilities],
    emailLogs: [...state.emailLogs],
    auditHistory: [...state.auditHistory],
    delegations: [...state.delegations],
    assignments: [...state.assignments],
    comments: [...state.comments],
    users: [...state.users],
  };
}

let cachedSnapshot = buildSnapshot();

function subscribe(listener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot() {
  return cachedSnapshot;
}

function notify() {
  persistState();
  cachedSnapshot = buildSnapshot();
  for (const listener of listeners) {
    listener(cachedSnapshot);
  }
}

/** Live mode: replace collections with data loaded from the backend, then re-render. */
export function setLiveState(next) {
  Object.keys(emptyState()).forEach((key) => {
    if (Array.isArray(next[key])) state[key] = next[key];
  });
  notify();
}

/** Live mode: clear everything (logout). */
export function clearLiveState() {
  setLiveState(emptyState());
}

export function getWorkflowSnapshot() {
  return buildSnapshot();
}

export function resetRecruitmentStore() {
  const fresh = createInitialState();
  Object.keys(state).forEach((key) => {
    state[key] = fresh[key];
  });
  notify();
}

export function useRecruitmentStore() {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}

export function nowStamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function todayIso() {
  return nowStamp().slice(0, 10);
}

export function addDaysIso(isoDate, days) {
  const d = new Date(`${String(isoDate).slice(0, 10)}T00:00:00`);
  d.setDate(d.getDate() + days);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/**
 * Résout l'acteur à partir d'un objet utilisateur (session) ou de son nom.
 * Lève une erreur si l'identité n'est pas reconnue.
 */
export function resolveActor(actor) {
  if (!actor) {
    throw new WorkflowError('Action impossible : aucun utilisateur connecté.', 'UNAUTHENTICATED');
  }
  if (typeof actor === 'object') {
    const name = actor.name || actor.userName;
    const role = actor.role;
    if (name && role) return { name, role, id: actor.id ?? null };
  }
  const name = typeof actor === 'string' ? actor : actor?.name;
  const known =
    state.users.find((u) => u.name === name) || MOCK_USERS.find((u) => u.name === name);
  if (!known) {
    throw new WorkflowError('Action impossible : utilisateur inconnu.', 'UNAUTHENTICATED');
  }
  return { name: known.name, role: known.role, id: known.id ?? null };
}

/**
 * Vérifie qu'un acteur humain détient la permission d'exécuter une action.
 * Retourne l'acteur résolu { name, role, id }.
 */
export function requireRole(actor, action) {
  const resolved = resolveActor(actor);
  if (!canRole(resolved.role, action)) {
    const allowed = (PERMISSIONS[action] || []).map((r) => ROLE_LABELS[r] || r).join(', ');
    throw new WorkflowError(
      `Action non autorisée pour le rôle « ${ROLE_LABELS[resolved.role] || resolved.role} ». Rôle(s) habilité(s) : ${allowed || 'aucun'}.`,
      'FORBIDDEN',
    );
  }
  return resolved;
}

export function nextNumericId(prefix, ids, { start = 1, pad = 3 } = {}) {
  const pattern = new RegExp(`^${prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(\\d+)$`);
  const numbers = (ids || [])
    .map((id) => {
      const match = String(id).match(pattern);
      return match ? Number(match[1]) : 0;
    })
    .filter((n) => Number.isFinite(n));
  const next = Math.max(start - 1, ...numbers) + 1;
  return `${prefix}${String(next).padStart(pad, '0')}`;
}

/**
 * Journalise une action dans la piste d'audit (règle 13 : qui, quand, avant, après,
 * confirmation humaine éventuelle d'une proposition IA).
 */
export function pushAudit({
  actor,
  role,
  recruitmentId,
  action,
  before = '',
  after = '',
  confirmedBy = null,
  aiAssisted = false,
  proposedBy = null,
}) {
  const entry = {
    id: nextNumericId(
      'AUD-',
      state.auditHistory.map((a) => a.id),
      { start: 100, pad: 3 },
    ),
    date: nowStamp(),
    actor: actor || 'Système Doxa',
    role: role || 'Workflow',
    recruitmentId: recruitmentId || 'Général',
    action,
    before: before || '',
    after: after || '',
    confirmedBy: confirmedBy || null,
    aiAssisted: Boolean(aiAssisted || confirmedBy),
    proposedBy: proposedBy || (aiAssisted || confirmedBy ? 'Assistant IA' : null),
  };
  state.auditHistory = [entry, ...state.auditHistory];
  return entry;
}

/** Enregistre un e-mail (jamais envoyé avant que la décision sous-jacente soit enregistrée). */
export function addEmailLog({
  candidateName,
  candidateEmail = '',
  recruitmentId,
  recruitmentTitle,
  template,
  subject,
  body = '',
  trigger = '',
  status = 'sent',
}) {
  const entry = {
    id: nextNumericId(
      'MAIL-',
      state.emailLogs.map((m) => m.id),
      { start: 1, pad: 2 },
    ),
    candidateName,
    candidateEmail:
      candidateEmail ||
      state.candidates.find((c) => c.name === candidateName)?.email ||
      '',
    recruitmentId: recruitmentId || '',
    recruitmentTitle: recruitmentTitle || '',
    template,
    subject,
    body,
    sentAt: nowStamp(),
    status,
    trigger,
  };
  state.emailLogs = [entry, ...state.emailLogs];
  return entry;
}

/** Commit : persiste et notifie tous les abonnés. Toute action métier termine par commit(). */
export function commit() {
  notify();
}

export function emptyFinalDecision() {
  return {
    status: 'idle',
    drhVote: null,
    drhNote: '',
    drhProposedAt: null,
    responsableVote: null,
    responsableNote: '',
    responsableVotedAt: null,
    chosenCandidateId: null,
    officialNote: '',
    recordedAt: null,
    recordedBy: null,
    history: [],
  };
}
