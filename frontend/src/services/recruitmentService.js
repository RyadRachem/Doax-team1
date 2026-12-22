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
  OPINION_DECISIONS,
  computeDecisionStatus,
  getDecisionChoiceLabel,
  saveResponsableShortlistOpinion,
  createRecruitmentRequest,
  resubmitRecruitmentRequest,
  commentOnRequest,
  reviewRecruitmentRequest,
  updateEvaluationGrid,
  lockEvaluationGrid,
  saveGridDraft,
  savePostingDraft,
  saveOfferDraft,
  submitPosting,
  reviewPosting,
  submitOfferStrategy,
  submitStrategy,
  reviewStrategy,
  proposeFinalDecision,
  voteFinalDecision,
  approveFinalDecision,
  recordFinalDecision,
  requestAdditionalEvaluation,
} from './workflow/requests.js';

export {
  getRejectionCodeLabel,
  moveCandidateToReview,
  shortlistCandidate,
  bulkShortlistCandidates,
  rejectCandidate,
  bulkRejectCandidates,
  requestCandidateDocuments,
  receiveCandidateDocuments,
  sendCandidateEmails,
  handoverShortlistToResponsable,
  submitComparativeSummary,
  recordCandidateWithdrawal,
} from './workflow/candidates.js';

export {
  findSlotConflicts,
  scheduleInterview,
  recordCandidateReply,
  rescheduleInterview,
  applyInterviewReschedule,
  remindMissingEvaluation,
  closeEvaluationPhase,
  saveEvaluationSheet,
  amendEvaluationSheet,
  declareAvailability,
  recordEvaluatorWithdrawal,
  respondToRsvpToken,
} from './workflow/evaluations.js';

export {
  isDelegationActive,
  isAssignmentActive,
  createDelegation,
  revokeDelegation,
  saveAssignment,
  endAssignment,
  updateUserRole,
} from './workflow/access.js';

export { confirmAiProposal, AI_CONFIRMABLE_ACTIONS } from './workflow/ai.js';

import { WORKFLOW_STEPS } from '../config/workflow.js';

/** Les 9 étapes officielles du workflow (utilisé par les tableaux de bord et le tracker). */
export function getWorkflowSteps() {
  return WORKFLOW_STEPS;
}
