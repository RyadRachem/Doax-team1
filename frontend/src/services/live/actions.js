/**
 * Live mode: the page actions, sent to the Doxa backend. Same names and arguments as services/workflow/*
 * so the pages do not change. Each action returns a promise that settles only once the backend answered
 * and the store was reloaded. Pages await it: the success toast is shown only after it resolves, and a
 * refusal rejects the promise with the backend's message (the page shows it; nothing is shown twice).
 */
import { backend } from '../agentApi.js';
import { NO_CANDIDATE, ADDITIONAL_EVALUATION } from '../../config/workflow.js';
import { CATEGORY_FROM_TIER, refs, reloadLive, toInstant } from './data.js';

function run(work) {
  const p = (async () => {
    try {
      const result = await work();
      // The write succeeded: a failed reload must not turn it into an error (the user would retry and
      // repeat the operation). The reload error is shown by the live status banner instead.
      await reloadLive().catch(() => {});
      return result;
    } catch (error) {
      reloadLive().catch(() => {}); // show the backend's current state after a refusal (e.g. a version conflict)
      throw error;
    }
  })();
  return p;
}

/** Not possible with the backend: thrown at once so the page's own try/catch shows the message. */
function unavailable(message) {
  throw new Error(message);
}

const key = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);
const post = (path, body, headers) => backend(path, { method: 'POST', body: body ?? {}, headers });
const patch = (path, body) => backend(path, { method: 'PATCH', body });
const put = (path, body) => backend(path, { method: 'PUT', body });
const req = (id) => {
  const r = refs.requests.get(id);
  if (!r) throw new Error('Demande introuvable. Rechargez la page.');
  return r;
};
const app = (id) => {
  const a = refs.applications.get(id);
  if (!a) throw new Error('Candidature introuvable. Rechargez la page.');
  return a;
};
const skillsIn = (skills = []) => skills
  .filter((s) => s?.name?.trim())
  .map((s) => ({ name: s.name.trim(), category: CATEGORY_FROM_TIER[s.tier] || 'nice' }));

/* ------------------------------- requests -------------------------------- */

export function createRecruitmentRequest({ title, location, headcount = 1, reasonType, reasonDetail, justification, skills }) {
  return run(async () => {
    const created = await post('/requests', {
      title, reason: reasonType, reason_details: reasonDetail, responsibilities: justification,
      positions: location ? [{ location, count: Math.max(1, Number(headcount) || 1) }] : [],
      skills: skillsIn(skills),
    });
    return post(`/requests/${created.id}/submit`, { version: created.version });
  });
}

export function resubmitRecruitmentRequest({ id, title, reasonType, reasonDetail, justification, skills }) {
  return run(async () => {
    // Send only what the manager changed: an omitted field must never clear the stored one
    // (an empty skills list would make the resubmission fail and lose the skills).
    const body = { version: req(id).version };
    if (title !== undefined) body.title = title;
    if (reasonType !== undefined) body.reason = reasonType;
    if (reasonDetail !== undefined) body.reason_details = reasonDetail;
    if (justification !== undefined) body.responsibilities = justification;
    if (skills !== undefined) body.skills = skillsIn(skills);
    const updated = await patch(`/requests/${id}`, body);
    return post(`/requests/${id}/submit`, { version: updated.version });
  });
}

/** Save a draft or returned request as edited in the structured form (all fields, same request). */
export function saveRequestFields({ id, body }) {
  return run(() => patch(`/requests/${id}`, { ...body, version: req(id).version }));
}

/** Save the edited request, then submit it at the version just written (a new submission version). */
export function submitRequestFields({ id, body }) {
  return run(async () => {
    const updated = await patch(`/requests/${id}`, { ...body, version: req(id).version });
    return post(`/requests/${id}/submit`, { version: updated.version });
  });
}

export function reviewRecruitmentRequest({ id, decision, reason }) {
  return run(async () => {
    const version = req(id).version;
    if (decision === 'approve' || decision === 'approved') return post(`/requests/${id}/review/approve`, { version });
    if (decision === 'return' || decision === 'returned') return post(`/requests/${id}/review/return`, { version, comment: reason });
    if (decision === 'reject' || decision === 'rejected') {
      return post(`/requests/${id}/review/reject`, { version, reason_code: 'other', reason_text: reason });
    }
    // An unknown action is a bug, never a refusal.
    throw new Error(`Action de revue inconnue : ${decision}`);
  });
}

/** HR gives the approved recruitment to its recruiter (and internal evaluator): only then do they see it. */
export function assignTeam({ id, recruiterId, evaluatorId }) {
  return run(async () => {
    for (const [userId, role] of [[recruiterId, 'recruiter'], [evaluatorId, 'internal_evaluator']]) {
      if (!userId) continue;
      try {
        await post('/assignments', { user_id: userId, request_id: id, role_in_request: role });
      } catch (err) {
        if (err?.code !== 'assignment_exists') throw err;  // already assigned: nothing to do
      }
    }
  });
}

export function commentOnRequest({ id, recruitmentId, text, comment }) {
  return run(() => post(`/requests/${id || recruitmentId}/comments`, { body: text || comment }));
}

export function updateEvaluationGrid({ id, skills, changeNote = '' }) {
  const fold = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
  const requested = new Map((req(id).skills || []).map((s) => [fold(s.name), s.name]));
  return run(() => put(`/requests/${id}/grid`, {
    version: req(id).grid?.version, change_reason: changeNote.trim() || null,
    // A criterion weighted 0 is not part of the grid. Only a skill of the request links to it; a
    // criterion the recruiter adds (e.g. "Communication") is kept as a free label.
    criteria: (skills || []).filter((s) => s?.name?.trim() && Number(s.weight) > 0).map((s) => ({
      label: s.name.trim(), skill: requested.get(fold(s.name)) || null, weight: Number(s.weight),
    })),
  }));
}

/* ---------------------------- posting / strategy -------------------------- */

async function ensure(path, current) {
  return current || post(path, {});
}

async function savePosting(id, content) {
  const posting = await ensure(`/requests/${id}/posting`, req(id).posting);
  return patch(`/requests/${id}/posting`, {
    version: posting.version, title: content?.title, responsibilities: content?.responsibilities,
    qualifications: content?.profile, employment_terms: content?.terms,
  });
}

export function savePostingDraft({ id, content }) {
  return run(() => savePosting(id, content));
}

export function submitPosting({ id, content }) {
  return run(async () => {
    const saved = await savePosting(id, content);
    return post(`/requests/${id}/posting/submit`, { version: saved.version });
  });
}

export function reviewPosting({ id, decision, comment }) {
  return run(() => {
    const version = req(id).posting?.version;
    return decision === 'approve' || decision === 'approved'
      ? post(`/requests/${id}/posting/approve`, { version })
      : post(`/requests/${id}/posting/return`, { version, comment });
  });
}

export function submitOfferStrategy({ id, channels }) {
  return run(async () => {
    const strategy = await ensure(`/requests/${id}/strategy`, req(id).strategy);
    const saved = await patch(`/requests/${id}/strategy`, {
      version: strategy.version,
      channels: (channels || []).filter((c) => c?.name?.trim()).map((c) => ({ name: c.name.trim(), justification: c.justification || null })),
    });
    return post(`/requests/${id}/strategy/submit`, { version: saved.version });
  });
}
export const submitStrategy = submitOfferStrategy;

export function reviewStrategy({ id, decision, comment }) {
  return run(() => {
    const version = req(id).strategy?.version;
    return decision === 'approve' || decision === 'accept' || decision === 'accepted'
      ? post(`/requests/${id}/strategy/approve`, { version })
      : post(`/requests/${id}/strategy/return`, { version, comment });
  });
}

/* ------------------------------ applications ------------------------------ */

async function startPreselectionIfNeeded(requestId) {
  const r = req(requestId);
  if (r.stage === 5) {
    const updated = await post(`/requests/${requestId}/preselection/start`, { version: r.version });
    refs.requests.set(requestId, { ...r, version: updated.version, stage: updated.stage });
  }
}

async function decide(candidateId, route, justification) {
  const a = app(candidateId);
  await startPreselectionIfNeeded(a.request_id);
  let version = a.version;
  if (a.status === 'received') { // the backend decides only on screened applications
    const classified = await patch(`/applications/${candidateId}/classification`, {
      version, classification: route === 'shortlist' ? 'priority' : 'unsuitable', note: justification,
    });
    version = classified.version;
  }
  const out = await post(`/applications/${candidateId}/${route}`, { version, justification });
  refs.applications.set(candidateId, { ...a, version: out.version, status: out.status });
  return out;
}

export function shortlistCandidate({ candidateId, justification }) {
  return run(() => decide(candidateId, 'shortlist', justification || 'Présélectionnée'));
}

export function rejectCandidate({ candidateId, rejectionReason, rejectionCode }) {
  return run(() => decide(candidateId, 'reject', rejectionReason || rejectionCode || 'Écartée'));
}

export function bulkShortlistCandidates({ candidateIds, justification }) {
  return run(async () => {
    for (const id of candidateIds || []) await decide(id, 'shortlist', justification || 'Présélectionnée');
  });
}

export function bulkRejectCandidates({ candidateIds, rejectionReason, rejectionCode }) {
  return run(async () => {
    for (const id of candidateIds || []) await decide(id, 'reject', rejectionReason || rejectionCode || 'Écartée');
  });
}

export function saveResponsableShortlistOpinion({ candidateId, decision, comment = '' }) {
  return run(async () => {
    const pending = refs.opinions.find((o) => o.application_id === candidateId && !o.given_at);
    if (!pending) throw new Error("Aucun avis n'a été demandé pour ce candidat par le recruteur.");
    return post(`/opinions/${pending.id}/answer`, {
      opinion: decision === 'reservations' ? 'reserved' : decision, comment: comment || null,
    });
  });
}

/** Recruiter asks the request's manager for an opinion on one application (stage 6). */
export function requestManagerOpinion({ candidateId, question }) {
  return run(() => post(`/applications/${candidateId}/opinions`, { question }));
}

export function sendCandidateEmails() {
  return unavailable("L'envoi libre d'e-mails aux candidats n'est pas encore disponible dans le backend. "
    + 'Les invitations et replanifications partent automatiquement depuis les entretiens.');
}

/* ------------------------------- interviews ------------------------------- */

const INTERVIEW_TYPE = (label) => {
  const t = String(label || '').toLowerCase();
  if (t.includes('rh') || t === 'hr') return 'hr';
  if (t.includes('situation')) return 'situational';
  if (t.includes('manager') || t.includes('responsable')) return 'manager';
  return 'technical';
};

const same = (a, b) => String(a || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()
  === String(b || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

export function scheduleInterview({ candidateId, type, date, time, durationMinutes = 60, location, prepare = '', evaluators = [], assignedSkills = [] }) {
  return run(async () => {
    const start = toInstant(date, time);
    const end = new Date(new Date(start).getTime() + Number(durationMinutes || 60) * 60000).toISOString();
    const seats = [];
    for (const name of evaluators) {
      const assessor = refs.assessors.find((a) => same(a.name, name));
      if (!assessor) throw new Error(`Évaluateur inconnu dans le backend : ${name}.`);
      const mine = assessor.skills.filter((s) => assignedSkills.some((k) => same(k, s.label)));
      const chosen = mine.length ? mine : assessor.skills.slice(0, 1);
      if (!chosen.length) throw new Error(`${name} n'a aucune compétence déclarée pour évaluer.`);
      for (const s of chosen) seats.push({ assessor_id: assessor.id, skill_id: s.id });
    }
    if (!seats.length) throw new Error('Choisissez au moins un évaluateur.');
    return post('/evaluator/interviews', {
      application_id: candidateId, type: INTERVIEW_TYPE(type), starts_at: start, ends_at: end,
      place_or_link: location || 'À confirmer', preparation: prepare || null, assessors: seats,
    }, { 'Idempotency-Key': key() });
  });
}

export function rescheduleInterview() {
  return unavailable('Pour replanifier, utilisez l’assistant (« replanifie les entretiens de … ») : il prépare '
    + 'la proposition et le message au candidat, et rien ne change avant votre confirmation.');
}
export const applyInterviewReschedule = rescheduleInterview;

export function recordEvaluatorWithdrawal() {
  return unavailable("Le désistement est déclaré par l'évaluateur opérationnel lui-même (espace « Disponibilités » "
    + 'ou assistant). Vous pourrez ensuite replanifier.');
}

export function remindMissingEvaluation({ evaluationId }) {
  return run(() => {
    const interviewId = String(evaluationId).startsWith('missing:') ? String(evaluationId).split(':')[1] : null;
    if (!interviewId) throw new Error('Cette fiche est déjà rendue.');
    return post(`/evaluation/interviews/${interviewId}/remind`, {}, { 'Idempotency-Key': key() });
  });
}

/* --------------------------- assessor: sheets ----------------------------- */

const RECOMMENDATION = (value) => {
  const v = String(value || '').toLowerCase();
  if (!v) return null;
  if (v.startsWith('fav') || v.includes('retenir') || v === 'yes') return 'favorable';
  if (v.startsWith('unfav') || v.startsWith('déf') || v.startsWith('def') || v === 'no') return 'unfavorable';
  return 'reserved';
};

export function saveEvaluationSheet({ evaluationId, criteria = [], globalComment = '', recommendation = '', submit = false }) {
  return run(async () => {
    const ref = refs.evaluations.get(evaluationId);
    if (!ref) throw new Error('Fiche introuvable. Rechargez la page.');
    const saved = await put(`/assessor/interviews/${ref.interviewId}/evaluation`, {
      version: ref.version, general_assessment: globalComment || null, recommendation: RECOMMENDATION(recommendation),
      scores: criteria.filter((c) => c.skillId).map((c) => ({
        skill_id: c.skillId, score: c.score === '' || c.score == null ? null : Number(c.score), observation: c.observation || null,
      })),
    });
    refs.evaluations.set(evaluationId, { ...ref, version: saved.version });
    if (submit) return post(`/assessor/interviews/${ref.interviewId}/evaluation/submit`, { version: saved.version });
    return saved;
  });
}
export const amendEvaluationSheet = saveEvaluationSheet;

export function declareAvailability({ date, start, end, type, reason = '' }) {
  return run(() => {
    const body = { starts_at: toInstant(date, start), ends_at: toInstant(date, end) };
    if (type === 'available' || type === 'availability') return post('/assessor/availabilities', body);
    if (type === 'withdrawal') return post('/assessor/withdrawals', { ...body, reason: reason || 'Désistement' });
    return post('/assessor/unavailabilities', { ...body, reason: reason || null });
  });
}

/* ------------------------------- decisions -------------------------------- */

const decisionBody = (candidateId, note) => (candidateId === NO_CANDIDATE
  ? { kind: 'hire_nobody', application_ids: [], justification: note || 'Aucun candidat retenu' }
  : { kind: 'hire', application_ids: [candidateId], justification: note || 'Candidat retenu' });

export function proposeFinalDecision({ id, candidateId, note }) {
  return run(() => {
    if (candidateId === ADDITIONAL_EVALUATION) return requestComplementary(id, note);
    return post(`/requests/${id}/decision`, decisionBody(candidateId, note));
  });
}

export function voteFinalDecision({ id, candidateId, note }) {
  return run(() => {
    const d = req(id).decision;
    if (!d || d.status !== 'pending') throw new Error('Aucune proposition de décision en attente.');
    const proposed = d.kind === 'hire_nobody' ? NO_CANDIDATE : d.application_ids?.[0];
    return candidateId === proposed
      ? post(`/requests/${id}/decision/validate`, { version: d.version })
      : post(`/requests/${id}/decision/refuse`, { version: d.version, reason: note || 'Désaccord avec la proposition' });
  });
}

/** HR's official record: only after both sides approved; hires / closes exactly once (POST /close). */
export function recordFinalDecision({ id, note }) {
  return run(() => {
    const r = req(id);
    if (!r.decision || r.decision.status !== 'validated') {
      throw new Error('La décision doit être approuvée par la DRH et le responsable avant son enregistrement.');
    }
    return post(`/requests/${id}/close`, { version: r.version, ...(note?.trim() && { justification: note.trim() }) });
  });
}

/* Live decision panel (both roles): explicit selection, approval, refusal, record. */

export function proposeDecision({ id, applicationIds = [], nobody = false, justification }) {
  return run(() => post(`/requests/${id}/decision`, nobody
    ? { kind: 'hire_nobody', application_ids: [], justification }
    : { kind: 'hire', application_ids: applicationIds, justification }));
}

export function approveDecision({ id }) {
  return run(() => {
    const d = req(id).decision;
    if (!d || d.status !== 'pending') throw new Error('Aucune proposition de décision en attente.');
    return post(`/requests/${id}/decision/validate`, { version: d.version });
  });
}

export function refuseDecision({ id, reason }) {
  return run(() => {
    const d = req(id).decision;
    if (!d || d.status !== 'pending') throw new Error('Aucune proposition de décision en attente.');
    return post(`/requests/${id}/decision/refuse`, { version: d.version, reason });
  });
}

export function requestComplementaryFor({ id, applicationIds, reason }) {
  return run(() => post(`/requests/${id}/complementary-evaluations`, { application_ids: applicationIds, reason }));
}

function requestComplementary(id, reason) {
  const ids = [...refs.applications.entries()]
    .filter(([, a]) => a.request_id === id && ['shortlisted', 'evaluated'].includes(a.status)).map(([appId]) => appId);
  if (!ids.length) throw new Error('Aucun candidat évalué pour une évaluation complémentaire.');
  return post(`/requests/${id}/complementary-evaluations`, { application_ids: ids, reason: reason || 'Évaluation complémentaire' });
}

export function requestAdditionalEvaluation({ id, reason }) {
  return run(() => requestComplementary(id, reason));
}

/* ------------------------- not in the backend (yet) ------------------------ */

export function createDelegation() {
  return unavailable("Les délégations n'existent pas encore dans le backend.");
}
export function revokeDelegation() {
  return unavailable("Les délégations n'existent pas encore dans le backend.");
}
export function confirmAiProposal() {
  return unavailable("Utilisez l'assistant : ses propositions sont confirmées sur leur carte.");
}

/* ------------------------------ DRH: accounts ----------------------------- */

export function createUserAccount({ fullName, email, role, temporaryPassword }) {
  return run(() => post('/users', {
    full_name: fullName, email, role, ...(temporaryPassword ? { temporary_password: temporaryPassword } : {}),
  }));
}

export function setUserActive({ userId, version, active }) {
  return run(() => patch(`/users/${userId}`, { version, is_active: active }));
}
