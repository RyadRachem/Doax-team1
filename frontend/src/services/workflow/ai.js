import { ROLE_LABELS } from '../../config/workflow.js';
import { requireRole, resolveActor, WorkflowError } from '../store.js';
import { AI_FORBIDDEN_ACTIONS } from '../../config/workflow.js';
import { runWithAiConfirmation, validationError, requireText } from './helpers.js';
import { createRecruitmentRequest } from './requests.js';
import { shortlistCandidate, rejectCandidate, bulkRejectCandidates } from './candidates.js';
import { rescheduleInterview, scheduleInterview } from './evaluations.js';

/**
 * Actions pour lesquelles l'assistant IA peut préparer une proposition
 * soumise à confirmation humaine explicite. Toute autre action est refusée.
 */
export const AI_CONFIRMABLE_ACTIONS = [
  'create_request',
  'shortlist_candidate',
  'reject_candidate',
  'bulk_reject',
  'reschedule_interview',
  'schedule_interview',
];

/** Action métier (permission) requise pour chaque type de proposition. */
const REQUIRED_PERMISSION = {
  create_request: 'request.create',
  shortlist_candidate: 'candidate.screen',
  reject_candidate: 'candidate.screen',
  bulk_reject: 'candidate.screen',
  reschedule_interview: 'interview.reschedule',
  schedule_interview: 'interview.schedule',
};

/**
 * Exécute une proposition IA UNIQUEMENT après confirmation explicite d'un humain habilité.
 * - Refuse toute action interdite à l'IA (règle 14) ou toute action hors liste blanche.
 * - Trace dans l'audit : acteur = humain confirmer, confirmedBy, proposedBy = Assistant IA.
 */
export function confirmAiProposal({ actionType, payload = {}, reason = '', confirmedBy }) {
  const human = resolveActor(confirmedBy);
  if (AI_FORBIDDEN_ACTIONS.includes(actionType)) {
    throw new WorkflowError(
      `L'assistant IA ne peut jamais exécuter « ${actionType} » : cette action relève exclusivement d'un humain habilité.`,
      'AI_FORBIDDEN',
    );
  }
  if (!AI_CONFIRMABLE_ACTIONS.includes(actionType)) {
    throw new WorkflowError(
      `Action « ${actionType} » non prise en charge par la confirmation IA.`,
      'AI_FORBIDDEN',
    );
  }
  requireRole(human, REQUIRED_PERMISSION[actionType]);
  const cleanReason = requireText(
    reason,
    'Le motif / la justification est obligatoire pour confirmer cette proposition.',
  );

  return runWithAiConfirmation(human.name, () => {
    switch (actionType) {
      case 'create_request': {
        return {
          type: actionType,
          result: createRequestFromProposal(payload, cleanReason, human),
        };
      }
      case 'shortlist_candidate': {
        return {
          type: actionType,
          result: shortlistCandidate({
            candidateId: payload.candidateId,
            justification: cleanReason,
            actor: human,
          }),
        };
      }
      case 'reject_candidate': {
        return {
          type: actionType,
          result: rejectCandidate({
            candidateId: payload.candidateId,
            rejectionCode: payload.rejectionCode,
            rejectionReason: cleanReason,
            actor: human,
          }),
        };
      }
      case 'bulk_reject': {
        return {
          type: actionType,
          result: bulkRejectCandidates({
            candidateIds: payload.candidateIds,
            rejectionCode: payload.rejectionCode,
            rejectionReason: cleanReason,
            actor: human,
          }),
        };
      }
      case 'reschedule_interview': {
        return {
          type: actionType,
          result: rescheduleInterview({
            interviewId: payload.interviewId,
            newDate: payload.newDate,
            newTime: payload.newTime,
            newEvaluators: payload.newEvaluators,
            strategy: payload.strategy || 'move',
            reason: cleanReason,
            actor: human,
          }),
        };
      }
      case 'schedule_interview': {
        if (!payload.candidateId) throw validationError('Proposition incomplète : candidat manquant.');
        return {
          type: actionType,
          result: scheduleInterview({
            ...payload,
            prepare: payload.prepare || cleanReason,
            actor: human,
          }),
        };
      }
      default:
        throw new WorkflowError('Proposition IA inconnue.', 'AI_FORBIDDEN');
    }
  });
}

function createRequestFromProposal(payload, cleanReason, human) {
  return createRecruitmentRequest({
    title: payload.title,
    department: payload.department,
    location: payload.location,
    contractType: payload.contractType,
    urgency: payload.urgency,
    headcount: payload.headcount,
    reasonType: payload.reasonType,
    reasonDetail: payload.reasonDetail,
    justification: cleanReason,
    skills: payload.skills,
    actor: human,
  });
}

export const AI_EXECUTOR_LABELS = ROLE_LABELS;
