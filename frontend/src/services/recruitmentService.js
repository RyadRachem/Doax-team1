/**
 * Couche d'actions métier Doxa (workflow 9 étapes, 5 rôles internes).
 * Chaque action vérifie le rôle (matrice PERMISSIONS), les préconditions d'étape / de statut,
 * journalise la transition dans la piste d'audit (avant / après) puis commit le store.
 */
export {
  useRecruitmentStore,
  getState,
  resetRecruitmentStore,
  getWorkflowSnapshot,
  WorkflowError,
  nowStamp,
  todayIso,
  addDaysIso,
  emptyFinalDecision,
} from './store.js';

export { WORKFLOW_STEPS as steps } from '../config/workflow.js';

export {
  ACTIVE_INTERVIEW_STATUSES,
  OPEN_CANDIDATE_STAGES,
  timeToMinutes,
  addMinutesToTime,
} from './workflow/helpers.js';

export {
  FINAL_DECISION_STATUSES,
  LIVE_DECISION_LABELS,
  OPINION_DECISIONS,
  computeDecisionStatus,
  getDecisionChoiceLabel,
  lockEvaluationGrid,
  saveGridDraft,
  saveOfferDraft,
  approveFinalDecision,
} from './workflow/requests.js';

export {
  getRejectionCodeLabel,
  moveCandidateToReview,
  requestCandidateDocuments,
  receiveCandidateDocuments,
  handoverShortlistToResponsable,
  submitComparativeSummary,
  recordCandidateWithdrawal,
} from './workflow/candidates.js';

export {
  findSlotConflicts,
  recordCandidateReply,
  closeEvaluationPhase,
  respondToRsvpToken,
} from './workflow/evaluations.js';

export {
  isDelegationActive,
  isAssignmentActive,
  saveAssignment,
  endAssignment,
  updateUserRole,
} from './workflow/access.js';

export { AI_CONFIRMABLE_ACTIONS } from './workflow/ai.js';

import { demo } from './agentApi.js';
import * as wfRequests from './workflow/requests.js';
import * as wfCandidates from './workflow/candidates.js';
import * as wfEvaluations from './workflow/evaluations.js';
import * as wfAccess from './workflow/access.js';
import * as wfAi from './workflow/ai.js';
import * as live from './live/actions.js';

const wf = { ...wfRequests, ...wfCandidates, ...wfEvaluations, ...wfAccess, ...wfAi };
/** Live mode (VITE_DEMO=false): actions go to the backend; demo mode keeps the in-browser workflow. */
const pick = (name) => (demo ? wf[name] : live[name]);
import { WORKFLOW_STEPS } from '../config/workflow.js';

export const createRecruitmentRequest = pick('createRecruitmentRequest');
export const resubmitRecruitmentRequest = pick('resubmitRecruitmentRequest');
export const commentOnRequest = pick('commentOnRequest');
export const reviewRecruitmentRequest = pick('reviewRecruitmentRequest');
export const updateEvaluationGrid = pick('updateEvaluationGrid');
export const savePostingDraft = pick('savePostingDraft');
export const submitPosting = pick('submitPosting');
export const reviewPosting = pick('reviewPosting');
export const submitOfferStrategy = pick('submitOfferStrategy');
export const submitStrategy = pick('submitStrategy');
export const reviewStrategy = pick('reviewStrategy');
export const proposeFinalDecision = pick('proposeFinalDecision');
export const voteFinalDecision = pick('voteFinalDecision');
export const recordFinalDecision = pick('recordFinalDecision');
export const requestAdditionalEvaluation = pick('requestAdditionalEvaluation');
export const saveResponsableShortlistOpinion = pick('saveResponsableShortlistOpinion');
export const shortlistCandidate = pick('shortlistCandidate');
export const bulkShortlistCandidates = pick('bulkShortlistCandidates');
export const rejectCandidate = pick('rejectCandidate');
export const bulkRejectCandidates = pick('bulkRejectCandidates');
export const sendCandidateEmails = pick('sendCandidateEmails');
export const scheduleInterview = pick('scheduleInterview');
export const rescheduleInterview = pick('rescheduleInterview');
export const applyInterviewReschedule = pick('applyInterviewReschedule');
export const remindMissingEvaluation = pick('remindMissingEvaluation');
export const saveEvaluationSheet = pick('saveEvaluationSheet');
export const amendEvaluationSheet = pick('amendEvaluationSheet');
export const declareAvailability = pick('declareAvailability');
export const recordEvaluatorWithdrawal = pick('recordEvaluatorWithdrawal');
export const createDelegation = pick('createDelegation');
export const revokeDelegation = pick('revokeDelegation');
export const confirmAiProposal = pick('confirmAiProposal');
export const { createUserAccount, setUserActive, requestManagerOpinion, assignTeam } = live;


/** Les 9 étapes officielles du workflow (utilisé par les tableaux de bord et le tracker). */
export function getWorkflowSteps() {
  return WORKFLOW_STEPS;
}
