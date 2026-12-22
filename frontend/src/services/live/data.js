/**
 * Live mode: loads everything the pages show from the Doxa backend and converts it to the shapes the
 * existing pages already use (store collections). Nothing here comes from the demo seed.
 *
 * Every read is scoped by the backend with the user's own token: a route the role may not call answers
 * 403/404 and simply contributes nothing.
 */
import { backend } from '../agentApi.js';
import { ROLE_LABELS, WORKFLOW_STEPS, EVIDENCE_TIERS, NO_CANDIDATE } from '../../config/workflow.js';
import { setLiveState } from '../store.js';

/* ----------------------------- small helpers ----------------------------- */

const ZONE = 'Africa/Algiers';
const PARTS = new Intl.DateTimeFormat('en-CA', {
  timeZone: ZONE, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function local(iso) {
  if (!iso) return { date: null, time: null, stamp: null };
  const p = Object.fromEntries(PARTS.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  const date = `${p.year}-${p.month}-${p.day}`;
  const time = `${p.hour}:${p.minute}`;
  return { date, time, stamp: `${date} ${time}` };
}
export const day = (iso) => local(iso).date;
export const stamp = (iso) => local(iso).stamp;
/** Local Algiers date + time ("2026-12-27", "10:00") to an ISO instant (Algeria is UTC+1, no DST). */
export const toInstant = (date, time) => `${date}T${(time || '00:00').slice(0, 5)}:00+01:00`;

export const BACKEND_TO_ROLE = {
  manager: 'responsable', hr: 'drh', recruiter: 'recruteur',
  internal_evaluator: 'evaluateur_interne', assessor: 'evaluateur_operationnel',
};
export const ROLE_TO_BACKEND = Object.fromEntries(Object.entries(BACKEND_TO_ROLE).map(([k, v]) => [v, k]));
const roleLabel = (backendRole) => ROLE_LABELS[BACKEND_TO_ROLE[backendRole]] || backendRole || '';

export const TIER_FROM_CATEGORY = { must: 'must_have', nice: 'nice_to_have', learnable: 'learnable' };
export const CATEGORY_FROM_TIER = { must_have: 'must', nice_to_have: 'nice', learnable: 'learnable' };

const norm = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

async function quiet(promise, fallback = null) {
  try {
    return await promise;
  } catch (error) {
    if ([403, 404, 409, 422].includes(error.status)) return fallback; // not for this role / not created yet
    throw error;
  }
}

export async function allPages(path, pageSize = 100) {
  const items = [];
  for (let page = 1; page < 50; page += 1) {
    const sep = path.includes('?') ? '&' : '?';
    const res = await backend(`${path}${sep}page=${page}&page_size=${pageSize}`);
    items.push(...(res.items || []));
    if (!res.items?.length || items.length >= (res.total ?? items.length)) break;
  }
  return items;
}

/* ------------------------------ references ------------------------------- */

/** Backend ids and versions the actions need; not shown by pages. */
export const refs = {
  me: null,
  requests: new Map(), // request id -> {version, posting, strategy, grid, decision, synthesis}
  applications: new Map(), // application id -> {version, status, request_id}
  interviews: new Map(), // interview id -> InterviewOut / MyInterviewOut
  assessors: [], // [{id, name, skills:[{id,label}]}]
  skills: [], // [{id,label}]
  usersById: new Map(),
  opinions: [],
  evaluations: new Map(), // sheet id -> {interviewId, version, scores}
};

/* -------------------------------- mappers -------------------------------- */

function mapUser(u) {
  const name = u.full_name || u.email;
  return {
    id: u.id, email: u.email, name,
    firstName: name.split(/\s+/)[0],
    initials: name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase(),
    role: BACKEND_TO_ROLE[u.role] || u.role,
    jobTitle: roleLabel(u.role),
    department: '',
    isDemo: false,
    active: u.is_active !== false,
    version: u.version,
  };
}

const POSTING_STATUS = { draft: 'draft', submitted: 'waiting', approved: 'approved', returned: 'returned' };
const STRATEGY_STATUS = { draft: 'draft', submitted: 'waiting', approved: 'accepted', returned: 'returned' };

function requestStatus(r) {
  if (r.status === 'approved') return 'progress';
  if (r.status === 'closed') return /nobody|no_hire|cancel/i.test(r.closure_kind || '') ? 'closed' : 'accepted';
  return { draft: 'waiting', submitted: 'waiting', returned: 'returned', rejected: 'rejected' }[r.status] || r.status;
}

function mapGrid(grid, tierOf) {
  if (!grid) return [];
  return [{
    version: `v${grid.version_no}`,
    locked: Boolean(grid.locked),
    createdAt: day(grid.locked_at) || null,
    lockedAt: day(grid.locked_at) || null,
    author: '',
    skills: (grid.criteria || []).map((c) => ({ name: c.label, tier: tierOf(c.skill || c.label), weight: c.weight })),
    changeNote: grid.change_reason || '',
  }];
}

function mapRequest(r, extra) {
  const { posting, strategy, grid, synthesis, decision } = extra;
  const tierByName = new Map((r.skills || []).map((s) => [norm(s.name), TIER_FROM_CATEGORY[s.category] || 'nice_to_have']));
  const tierOf = (name) => tierByName.get(norm(name)) || 'nice_to_have';
  const weightByName = new Map((grid?.criteria || []).map((c) => [norm(c.skill || c.label), c.weight]));
  const step = WORKFLOW_STEPS.find((s) => s.step === r.stage);
  const positions = r.positions || [];
  const choice = decision ? (decision.kind === 'hire_nobody' ? NO_CANDIDATE : decision.application_ids?.[0] || null) : null;
  // Recorded = HR officially closed the case after both approvals (validation alone is not a record).
  const recorded = decision?.status === 'validated' && r.status === 'closed';
  // A refusal comes from the side that had not approved (the proposer's approval stays recorded).
  const refusedByHr = decision?.status === 'refused' && !decision.hr_validated_at;
  return {
    id: r.id,
    title: r.title || '(sans titre)',
    department: r.department || '',
    experience: r.experience || '',
    additionalInfo: r.additional_info || '',
    languages: r.languages || [],
    tools: r.tools || [],
    startDate: r.start_date || '',
    positions,
    submissions: r.submissions ?? null,
    location: positions.map((p) => p.location).filter(Boolean).join(', '),
    contractType: '',
    urgency: '',
    headcount: positions.reduce((n, p) => n + (p.count || 0), 0) || 1,
    reasonType: r.reason || '',
    reasonDetail: r.reason_details || '',
    justification: r.responsibilities || '',
    skills: (r.skills || []).map((s) => ({
      category: s.category, name: s.name, tier: TIER_FROM_CATEGORY[s.category] || 'nice_to_have', weight: weightByName.get(norm(s.name)) ?? 0,
    })),
    gridVersions: mapGrid(grid, tierOf),
    gridVersion: grid ? `v${grid.version_no}` : null,
    gridLocked: Boolean(grid?.locked),
    currentStep: r.stage || 1,
    status: requestStatus(r),
    backendStatus: r.status,
    currentActor: step?.actor || '',
    requestedBy: r.manager?.full_name || '',
    requestedById: r.manager?.id || null,
    createdAt: day(r.created_at),
    updatedAt: day(r.updated_at),
    pendingSince: day(r.updated_at),
    returnReason: r.status === 'returned' ? r.rejection_text || '' : '',
    rejectionReason: r.status === 'rejected' ? r.rejection_text || '' : '',
    requestVersions: [],
    posting: posting ? {
      status: POSTING_STATUS[posting.status] || posting.status,
      version: `v${posting.version}`,
      content: {
        title: posting.title || '', responsibilities: posting.responsibilities || '',
        profile: posting.qualifications || '', terms: posting.employment_terms || '',
      },
      submittedAt: posting.status !== 'draft' ? stamp(posting.updated_at) : null,
      submittedBy: null, reviewedAt: null, reviewedBy: null,
      drhComment: posting.review_comment || '',
      versions: [],
    } : { status: 'none', version: null, content: { title: '', responsibilities: '', profile: '', terms: '' },
      submittedAt: null, submittedBy: null, reviewedAt: null, reviewedBy: null, drhComment: '', versions: [] },
    strategy: strategy ? {
      status: STRATEGY_STATUS[strategy.status] || strategy.status,
      version: `v${strategy.version}`,
      channels: (strategy.channels || []).map((c) => ({ name: c.name, justification: c.justification || '' })),
      summary: '',
      submittedAt: strategy.status !== 'draft' ? stamp(strategy.updated_at) : null,
      submittedBy: null, reviewedAt: null, reviewedBy: null,
      drhComment: strategy.review_comment || '',
      versions: [],
    } : { status: 'none', version: null, channels: [], summary: '', submittedAt: null, submittedBy: null,
      reviewedAt: null, reviewedBy: null, drhComment: '', versions: [] },
    shortlistHandedOverAt: r.stage >= 7 ? day(r.updated_at) : null,
    shortlistNote: '',
    summary: synthesis ? {
      status: synthesis.forwarded_at ? 'submitted' : 'draft',
      notes: synthesis.summary || '',
      compiledAt: stamp(synthesis.updated_at),
      submittedAt: stamp(synthesis.forwarded_at),
      submittedBy: null,
    } : { status: 'none', notes: '', compiledAt: null, submittedAt: null, submittedBy: null },
    finalDecision: {
      status: recorded ? 'recorded' : decision ? 'proposed' : 'idle',
      // Each side's vote comes only from its own explicit approval or refusal, never from proposed_by.
      drhVote: decision?.hr_validated_at ? choice
        : refusedByHr ? 'refused' : null,
      drhNote: decision?.justification || '',
      drhProposedAt: stamp(decision?.created_at),
      responsableVote: decision?.manager_validated_at ? choice
        : decision?.status === 'refused' && !refusedByHr ? 'refused' : null,
      responsableNote: decision?.refusal_reason || '',
      responsableVotedAt: stamp(decision?.manager_validated_at),
      chosenCandidateId: recorded ? choice : null,
      officialNote: recorded ? decision.justification || '' : '',
      recordedAt: recorded ? stamp(r.closed_at || r.updated_at) : null,
      recordedBy: null,
      history: [],
    },
    additionalEvaluation: null,
  };
}

function evidenceLevel(type) {
  const t = norm(type);
  if (t.includes('prof') || t.includes('work') || t.includes('experience')) return EVIDENCE_TIERS.PRO;
  if (t.includes('acad') || t.includes('project') || t.includes('projet')) return EVIDENCE_TIERS.ACADEMIC;
  if (t.includes('train') || t.includes('cert') || t.includes('format')) return EVIDENCE_TIERS.TRAINING;
  return EVIDENCE_TIERS.MENTIONED;
}

const APPLICATION_STAGE = {
  received: 'received', screening: 'review', shortlisted: 'shortlisted', evaluated: 'evaluated',
  rejected: 'rejected', withdrawn: 'withdrawn', hired: 'selected',
};

function mapApplication(a, requestId, rec, opinion, hasInterview) {
  const matches = a.matches || [];
  const bySkill = new Map();
  for (const m of matches) {
    const level = evidenceLevel(m.evidence_type);
    const prev = bySkill.get(m.skill);
    if (!prev || level === EVIDENCE_TIERS.PRO) bySkill.set(m.skill, level);
  }
  const wanted = rec?.skills?.length || 0;
  const covered = rec ? rec.skills.filter((s) => bySkill.has(s.name) || [...bySkill.keys()].some((k) => norm(k) === norm(s.name))).length : 0;
  let stage = APPLICATION_STAGE[a.status] || a.status;
  if (stage === 'shortlisted' && hasInterview) stage = 'interview';
  return {
    id: a.id,
    recruitmentId: requestId,
    name: a.candidate_name || a.full_name || '',
    email: a.email || '',
    phone: a.phone || '',
    city: a.city || '',
    experienceYears: a.estimated_experience_months != null ? Math.round(a.estimated_experience_months / 1.2) / 10 : null,
    source: a.source || a.channel || '',
    matchScore: wanted ? Math.round((covered / wanted) * 100) : 0,
    stage,
    appliedAt: day(a.received_at),
    cvSummary: (a.skills || []).join(', '),
    skillsEvidence: [...bySkill.entries()].map(([skill, level]) => ({ skill, level })),
    evidence: matches.map((m) => ({ skill: m.skill, type: m.evidence_type, page: m.page, quote: m.quotation })),
    shortlistJustification: a.status === 'shortlisted' ? a.decision_reason || '' : '',
    rejectionReason: a.status === 'rejected' ? a.decision_reason || '' : '',
    rejectionCode: '',
    responsableOpinion: opinion?.opinion ? {
      decision: opinion.opinion === 'reserved' ? 'reservations' : opinion.opinion,
      comment: opinion.comment || '', actor: '', date: stamp(opinion.given_at),
    } : null,
    documents: [],
    documentsRequestedAt: null,
    documentsReceivedAt: null,
    history: [],
    classification: a.classification || null,
  };
}

const INTERVIEW_STATUS = {
  proposed: 'proposed', invited: 'proposed', confirmed: 'confirmed', held: 'completed', evaluated: 'completed',
  to_reschedule: 'needs_rescheduling', cancelled: 'cancelled',
};

// French labels; INTERVIEW_TYPE in actions.js maps them back to the backend codes.
const INTERVIEW_TYPE_LABEL = { technical: 'Technique', hr: 'RH', situational: 'Mise en situation', manager: 'Manager' };

function mapInterview(iv) {
  const start = local(iv.starts_at);
  const active = (iv.assessors || []).filter((a) => a.status !== 'withdrawn');
  const names = [...new Set(active.map((a) => a.assessor_name))];
  return {
    id: iv.id,
    recruitmentId: iv.request_id,
    candidateId: iv.application_id,
    candidateName: iv.candidate?.full_name || iv.candidate_name || '',
    type: INTERVIEW_TYPE_LABEL[iv.type] || iv.type,
    date: start.date,
    time: start.time,
    durationMinutes: iv.duration_minutes || (iv.ends_at ? Math.round((new Date(iv.ends_at) - new Date(iv.starts_at)) / 60000) : 60),
    modality: '',
    location: iv.location || '',
    whoMeet: names.join(', '),
    prepare: iv.preparation || '',
    evaluators: names,
    assignedSkills: [...new Set(active.map((a) => a.skill_label).concat((iv.my_skills || []).map((s) => s.label)))].filter(Boolean),
    status: INTERVIEW_STATUS[iv.status] || iv.status,
    candidateReply: iv.confirmed_at || iv.status === 'confirmed' ? 'accepted' : 'pending',
    hasConflict: iv.status === 'to_reschedule',
    conflictNote: iv.status === 'to_reschedule'
      ? (iv.assessors || []).filter((a) => a.status === 'withdrawn').map((a) => `${a.assessor_name} : ${a.withdrawal_reason || 'désistement'}`).join(' ; ')
      : '',
    rescheduleProposal: '',
    round: 1,
    rsvpToken: null,
    createdAt: null,
    history: [],
    jobTitle: iv.job_title || '',
  };
}

/* --------------------------------- load ---------------------------------- */

let loading = null;
let queued = null;

// Load status, so a failed load is shown as an error with a retry, never as empty data.
const statusListeners = new Set();
let liveStatus = { loading: false, error: '', loadedAt: 0 };
function setLiveStatus(patch) {
  liveStatus = { ...liveStatus, ...patch };
  statusListeners.forEach((listener) => listener());
}
export function subscribeLiveStatus(listener) {
  statusListeners.add(listener);
  return () => statusListeners.delete(listener);
}
export function getLiveStatus() {
  return liveStatus;
}

/**
 * Loads every collection for the signed-in user and replaces the store.
 * A call made while a load is running queues exactly one more load after it, so data written
 * just before the call is never answered by a load that started earlier.
 */
export function loadLive(user) {
  if (!loading) {
    setLiveStatus({ loading: true });
    loading = doLoad(user)
      .then(() => setLiveStatus({ loading: false, error: '', loadedAt: Date.now() }))
      .catch((error) => {
        setLiveStatus({ loading: false, error: error?.message || 'Le serveur ne répond pas.' });
        throw error;
      })
      .finally(() => { loading = null; });
    return loading;
  }
  if (!queued) queued = loading.catch(() => {}).then(() => { queued = null; return loadLive(user); });
  return queued;
}

async function doLoad(user) {
  const role = ROLE_TO_BACKEND[user.role] || user.role;
  refs.me = user;

  // People: HR sees the directory; others at least see themselves.
  const users = role === 'hr' ? (await quiet(allPages('/users'), [])).map(mapUser) : [];
  if (!users.some((u) => u.id === user.id)) {
    users.push({ id: user.id, email: user.email, name: user.name, firstName: user.name.split(/\s+/)[0],
      initials: user.initials, role: user.role, jobTitle: ROLE_LABELS[user.role] || '', department: '', isDemo: false, active: true });
  }
  refs.usersById = new Map(users.map((u) => [u.id, u]));

  const requests = (await quiet(allPages('/requests'), [])) || [];
  const isEvaluator = role === 'internal_evaluator';
  const isAssessor = role === 'assessor';

  // Interviews (evaluator: all of his recruitments; assessor: his own).
  let interviewRows = [];
  if (isEvaluator) interviewRows = (await quiet(allPages('/evaluation/interviews'), [])) || [];
  if (isAssessor) interviewRows = (await quiet(allPages('/assessor/interviews'), [])) || [];
  refs.interviews = new Map(interviewRows.map((iv) => [iv.id, iv]));
  const interviewedApps = new Set(interviewRows.map((iv) => iv.application_id).filter(Boolean));

  if (role === 'manager') refs.opinions = (await quiet(backend('/opinions'), [])) || [];
  const opinionByApp = new Map(refs.opinions.map((o) => [o.application_id, o]));

  const recruitments = [];
  const candidates = [];
  const comments = [];
  const evaluations = [];
  refs.requests = new Map();
  refs.applications = new Map();
  refs.evaluations = new Map();

  await Promise.all(requests.map(async (r) => {
    const base = `/requests/${r.id}`;
    const late = r.status === 'approved' || r.status === 'closed';
    const [posting, strategy, grid, commentRows, synthesis, decision, apps, evals] = await Promise.all([
      late ? quiet(backend(`${base}/posting`)) : null,
      late ? quiet(backend(`${base}/strategy`)) : null,
      quiet(backend(`${base}/grid`)),
      quiet(backend(`${base}/comments`), []),
      late && r.stage >= 8 ? quiet(backend(`${base}/synthesis`)) : null,
      late && r.stage >= 9 ? quiet(backend(`${base}/decision`)) : null,
      late && (role === 'recruiter' || role === 'hr' || role === 'manager') ? quiet(allPages(`${base}/applications`), []) : [],
      late && r.stage >= 7 && !isAssessor ? quiet(backend(`${base}/evaluations`), []) : [],
    ]);
    refs.requests.set(r.id, { version: r.version, stage: r.stage, status: r.status, skills: r.skills || [], posting, strategy, grid, synthesis, decision });
    const rec = mapRequest(r, { posting, strategy, grid, synthesis, decision });
    // The return comment lives in the thread (kind "return"); show the latest one on the card.
    if (r.status === 'returned' && !rec.returnReason) {
      const lastReturn = [...(commentRows || [])].reverse().find((c) => c.kind === 'return');
      rec.returnReason = lastReturn?.body || '';
    }
    recruitments.push(rec);
    for (const c of commentRows || []) {
      comments.push({ id: c.id, recruitmentId: r.id, author: c.author?.full_name || '', role: roleLabel(c.author_role),
        authorRole: c.author_role, text: c.body, date: stamp(c.created_at), kind: c.kind, version: c.submission_no ?? null });
    }
    for (const a of apps || []) {
      refs.applications.set(a.id, { version: a.version, status: a.status, request_id: r.id });
      candidates.push(mapApplication(a, r.id, rec, opinionByApp.get(a.id), interviewedApps.has(a.id)));
    }
    for (const ce of evals || []) {
      for (const e of ce.evaluations || []) {
        evaluations.push({
          id: e.id, interviewId: e.interview_id, recruitmentId: r.id, candidateId: ce.application_id,
          candidateName: ce.candidate_name, evaluatorName: e.assessor_name, gridVersion: rec.gridVersion,
          flagged: false, flagNote: '', status: e.submitted_at ? 'submitted' : 'draft', locked: Boolean(e.submitted_at),
          round: 1, updatedAt: stamp(e.submitted_at), lockedAt: stamp(e.submitted_at),
          criteria: (e.scores || []).map((s) => ({ name: s.skill ?? s.skill_label ?? '', weight: 0, score: s.score, observation: s.observation || '', evidence: '' })),
          globalComment: e.general_assessment || '', recommendation: e.recommendation || '',
          assessorId: e.assessor_id,
        });
      }
    }
  }));

  // Evaluator: "missing" sheets for every active assessor seat without a submitted evaluation (for reminders).
  if (isEvaluator) {
    for (const iv of interviewRows) {
      if (!['held', 'confirmed', 'invited', 'proposed', 'evaluated'].includes(iv.status)) continue;
      if (iv.evaluations_submitted >= iv.evaluations_expected) continue;
      const seats = new Map();
      for (const a of iv.assessors || []) if (a.status !== 'withdrawn') seats.set(a.assessor_id, a);
      for (const [assessorId, a] of seats) {
        const done = evaluations.some((e) => e.interviewId === iv.id && e.assessorId === assessorId && e.status === 'submitted');
        if (done) continue;
        evaluations.push({
          id: `missing:${iv.id}:${assessorId}`, interviewId: iv.id, recruitmentId: iv.request_id,
          candidateId: iv.application_id, candidateName: iv.candidate?.full_name || '', evaluatorName: a.assessor_name,
          gridVersion: null, flagged: false, flagNote: '', status: 'missing', locked: false, round: 1,
          updatedAt: null, lockedAt: null, criteria: [], globalComment: '', recommendation: '',
        });
      }
    }
  }

  // Assessor: his own evaluation sheet for each interview.
  if (isAssessor) {
    await Promise.all(interviewRows.map(async (iv) => {
      const e = await quiet(backend(`/assessor/interviews/${iv.id}/evaluation`));
      const scores = new Map((e?.scores || []).map((s) => [s.skill_id, s]));
      const criteria = (iv.my_skills || []).map((s) => ({
        skillId: s.id, name: s.label, weight: 0, score: scores.get(s.id)?.score ?? null,
        observation: scores.get(s.id)?.observation || '', evidence: '',
      }));
      const status = e?.status === 'submitted' ? 'submitted' : e?.status === 'draft' ? 'draft' : 'missing';
      refs.evaluations.set(iv.id, { interviewId: iv.id, version: e?.version ?? 0 });
      evaluations.push({
        id: iv.id, interviewId: iv.id, recruitmentId: iv.request_id || '', candidateId: iv.application_id || '',
        candidateName: iv.candidate_name, evaluatorName: user.name, gridVersion: null, flagged: false, flagNote: '',
        status, locked: status === 'submitted' || Boolean(e?.read_only), round: 1, updatedAt: stamp(e?.updated_at),
        lockedAt: stamp(e?.submitted_at), criteria, globalComment: e?.general_assessment || '', recommendation: e?.recommendation || '',
      });
    }));
  }

  // Availabilities: the assessor's own windows; the evaluator sees every assessor's declared windows.
  const availabilities = [];
  const addWindow = (id, who, startIso, endIso, type, reason = '') => {
    const s = local(startIso); const e = local(endIso);
    availabilities.push({ id, evaluatorName: who, date: s.date, start: s.time, end: e.time, type, reason, createdAt: null });
  };
  if (isAssessor) {
    for (const a of (await quiet(backend('/assessor/availabilities'), [])) || []) addWindow(a.id, user.name, a.starts_at, a.ends_at, 'available');
  }
  if (isEvaluator || role === 'recruiter') {
    const rows = (await quiet(allPages('/evaluation/assessors'), [])) || [];
    refs.assessors = rows.map((r) => ({ id: r.id, name: r.full_name, skills: (r.skills || []).map((s) => ({ id: s.skill_id, label: s.label })) }));
    for (const r of rows) for (const a of r.availabilities || []) addWindow(`${r.id}:${a.id}`, r.full_name, a.starts_at, a.ends_at, 'available');
    refs.skills = (await quiet(backend('/evaluation/skills'), [])) || [];
  }

  // Assignments, audit and e-mail logs (HR supervision).
  let assignments = [];
  if (role === 'hr') {
    assignments = ((await quiet(allPages('/assignments'), [])) || []).map((a) => ({
      id: a.id, recruitmentId: a.request_id, userId: a.user_id, roleCode: a.role_in_request,
      userName: refs.usersById.get(a.user_id)?.name || a.user_id,
      role: roleLabel(a.role_in_request), startDate: day(a.starts_at), endDate: day(a.ends_at) || '', note: '', active: a.active,
    }));
  }
  // No live page shows the audit or e-mail logs any more (DRH history page removed).
  const auditHistory = [];
  const emailLogs = [];

  recruitments.sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
  setLiveState({
    recruitments, candidates, interviews: interviewRows.map(mapInterview), evaluations, availabilities,
    emailLogs, auditHistory, delegations: [], assignments, comments, users,
  });
}

/** Reload after a change (or when the assistant executed an action). */
export function reloadLive() {
  return refs.me ? loadLive(refs.me) : Promise.resolve();
}
