import test from 'node:test';
import assert from 'node:assert/strict';

import {
  SKILL_TIERS,
  analyzeJobRequestDraft,
  answerCandidateGapQuestion,
  buildDecisionComparison,
  invokeAiWithResilience,
  proposeRescheduleOptions,
  screenCandidatesByQuery,
  validateJobRequest,
} from '../src/services/challengeEngine.js';
import {
  bulkRejectCandidates,
  bulkShortlistCandidates,
  createRecruitmentRequest,
  getWorkflowSnapshot,
  proposeFinalDecision,
  recordEvaluatorWithdrawal,
  recordFinalDecision,
  rejectCandidate,
  requestAdditionalEvaluation,
  rescheduleInterview,
  resetRecruitmentStore,
  respondToRsvpToken,
  voteFinalDecision,
} from '../src/services/recruitmentService.js';
import { NO_CANDIDATE } from '../src/config/workflow.js';

const RESPONSABLE = { id: 'usr-nassim', name: 'Nassim Benali', role: 'responsable' };
const DRH = { id: 'usr-samira', name: 'Samira Haddad', role: 'drh' };
const RECRUTEUR = { id: 'usr-ines', name: 'Inès Mansouri', role: 'recruteur' };
const INTERNE = { id: 'usr-amel', name: 'Amel Khelifi', role: 'evaluateur_interne' };

test('AI resilience handles timeout, rate limit, invalid response, and unavailable service', async () => {
  const timeoutRes = await invokeAiWithResilience(
    () => new Promise((resolve) => setTimeout(() => resolve({ ok: true }), 150)),
    { timeoutMs: 20 },
  );
  assert.equal(timeoutRes.ok, false);
  assert.equal(timeoutRes.error.code, 'AI_TIMEOUT');

  const rateLimitRes = await invokeAiWithResilience(() => {
    const err = new Error('Too many requests');
    err.status = 429;
    throw err;
  });
  assert.equal(rateLimitRes.ok, false);
  assert.equal(rateLimitRes.error.code, 'AI_RATE_LIMIT');

  const invalidRes = await invokeAiWithResilience(
    () => ({ incomplete: true }),
    { validate: (d) => Boolean(d?.draft?.title) },
  );
  assert.equal(invalidRes.ok, false);
  assert.equal(invalidRes.error.code, 'AI_INVALID_RESPONSE');

  const unavailableRes = await invokeAiWithResilience(() => {
    throw new Error('Upstream down');
  });
  assert.equal(unavailableRes.ok, false);
  assert.equal(unavailableRes.error.code, 'AI_UNAVAILABLE');
});

test('Scenario 1: Intelligent Job Request Assistant (clarification, classification, validation, RBAC, audit)', () => {
  resetRecruitmentStore();

  const vague = analyzeJobRequestDraft({ rawPrompt: 'Besoin data' });
  assert.equal(vague.isVague, true);
  assert.ok(vague.questions.length >= 3);
  assert.ok(vague.draft.skills.some((s) => s.tier === 'must_have'));
  assert.ok(vague.draft.skills.some((s) => s.reason));

  const badValidation = validateJobRequest({
    title: 'Analyste',
    justification: 'Besoin urgent',
    skills: [{ name: 'Python', tier: 'nice_to_have', level: SKILL_TIERS.NICE_TO_HAVE }],
  });
  assert.equal(badValidation.valid, false);

  assert.throws(
    () =>
      createRecruitmentRequest({
        ...vague.draft,
        actor: RECRUTEUR,
      }),
    /non autorisée/i,
  );

  const created = createRecruitmentRequest({
    ...vague.draft,
    aiAssisted: true,
    actor: RESPONSABLE,
  });
  assert.equal(created.currentStep, 2);
  assert.equal(created.status, 'waiting');

  const snap = getWorkflowSnapshot();
  const auditEntry = snap.auditHistory.find((a) => a.recruitmentId === created.id);
  assert.ok(auditEntry);
  assert.equal(auditEntry.aiAssisted, true);
  assert.equal(auditEntry.confirmedBy, RESPONSABLE.name);
});

test('Scenario 2: Evidence-Based CV Screening (search, passages, gap Q&A, mandatory rejection reason, bulk actions)', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();

  const results = screenCandidatesByQuery({
    query: 'SQL Power BI',
    candidates: snap.candidates,
    recruitments: snap.recruitments,
  });
  assert.ok(results.length > 0);
  const top = results[0];
  assert.ok(top.criteria.some((c) => c.passage && c.pageRef));

  const gapText = answerCandidateGapQuestion({
    candidate: top.candidate,
    recruitment: top.recruitment,
    question: 'Pourquoi ce candidat est-il absent ou écarté ?',
  });
  assert.match(gapText, /Analyse factuelle/);

  const openCand = snap.candidates.find((c) => {
    const r = snap.recruitments.find((rec) => rec.id === c.recruitmentId);
    return (
      r &&
      r.status === 'progress' &&
      (r.currentStep === 5 || r.currentStep === 6) &&
      ['received', 'review'].includes(c.stage)
    );
  });
  assert.ok(openCand);

  assert.throws(
    () =>
      rejectCandidate({
        candidateId: openCand.id,
        rejectionCode: 'must_have_missing',
        rejectionReason: '   ',
        actor: RECRUTEUR,
      }),
    /obligatoire/i,
  );

  const rejected = rejectCandidate({
    candidateId: openCand.id,
    rejectionCode: 'must_have_missing',
    rejectionReason: 'Aucune preuve SQL en production.',
    actor: RECRUTEUR,
  });
  assert.equal(rejected.stage, 'rejected');
  assert.equal(rejected.rejectionReason, 'Aucune preuve SQL en production.');
  assert.ok(rejected.history.length >= 1);

  const reviewCands = getWorkflowSnapshot().candidates.filter((c) => {
    const r = snap.recruitments.find((rec) => rec.id === c.recruitmentId);
    return (
      r &&
      r.status === 'progress' &&
      (r.currentStep === 5 || r.currentStep === 6) &&
      ['received', 'review'].includes(c.stage)
    );
  });
  if (reviewCands.length >= 1) {
    const bulkRes = bulkShortlistCandidates({
      candidateIds: [reviewCands[0].id],
      justification: 'Preuves vérifiées sur SQL et Power BI.',
      actor: RECRUTEUR,
    });
    assert.equal(bulkRes.count, 1);
  }

  assert.throws(
    () =>
      bulkRejectCandidates({
        candidateIds: [openCand.id],
        rejectionCode: 'other',
        rejectionReason: 'Test',
        actor: RESPONSABLE,
      }),
    /non autorisée/i,
  );
});

test('Scenario 3: Intelligent Interview Rescheduling (withdrawal, ordered proposals, double-booking guard, RSVP token)', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const target = snap.interviews.find((i) => i.id === 'INT-901') || snap.interviews[0];
  assert.ok(target);

  assert.throws(
    () =>
      recordEvaluatorWithdrawal({
        interviewId: target.id,
        evaluatorName: target.evaluators[0],
        reason: '',
        actor: INTERNE,
      }),
    /obligatoire/i,
  );

  const options = proposeRescheduleOptions({
    interview: target,
    interviews: snap.interviews,
    availabilities: snap.availabilities,
    users: snap.users,
  });
  assert.equal(options.length >= 2, true);
  assert.equal(options[0].priority, 1);
  assert.equal(options[options.length - 1].strategy, 'ask_candidate');

  const chosen = options[0];
  const emailsBefore = getWorkflowSnapshot().emailLogs.length;

  const updated = rescheduleInterview({
    interviewId: target.id,
    newDate: chosen.after.date,
    newTime: chosen.after.time,
    newEvaluators: chosen.after.evaluators,
    strategy: chosen.strategy,
    reason: 'Remplacement suite au désistement motivé.',
    actor: INTERNE,
  });
  assert.equal(updated.hasConflict, false);
  assert.equal(getWorkflowSnapshot().emailLogs.length, emailsBefore + 1);
  assert.ok(updated.history.length >= 2);

  const rsvpUpdated = respondToRsvpToken({
    token: updated.rsvpToken,
    reply: 'accepted',
  });
  assert.equal(rsvpUpdated.candidateReply, 'accepted');
  assert.equal(rsvpUpdated.status, 'confirmed');
});

test('Scenario 4: HR Decision Comparison Assistant (mismatches, joint approval, NO_CANDIDATE, additional evaluation)', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const rec = snap.recruitments.find((r) => r.currentStep === 9 && r.finalDecision?.status !== 'recorded');
  assert.ok(rec);

  const recCands = snap.candidates.filter((c) => c.recruitmentId === rec.id);
  const comp = buildDecisionComparison({
    recruitment: rec,
    candidates: recCands,
    evaluations: snap.evaluations,
  });
  assert.ok(comp);
  assert.ok(Array.isArray(comp.matrix));
  assert.ok(Array.isArray(comp.verificationPoints));
  assert.ok(Array.isArray(comp.suggestedQuestions));

  // Cannot record before both DRH and Responsable agree
  assert.throws(
    () => recordFinalDecision({ id: rec.id, note: 'Test', actor: DRH }),
    /Accord conjoint incomplet|Désaccord/i,
  );

  proposeFinalDecision({
    id: rec.id,
    candidateId: NO_CANDIDATE,
    note: 'Aucun candidat ne couvre les indispensables.',
    actor: DRH,
  });

  // Responsable cannot record final decision
  assert.throws(
    () => recordFinalDecision({ id: rec.id, note: 'Test', actor: RESPONSABLE }),
    /non autorisée/i,
  );

  voteFinalDecision({
    id: rec.id,
    candidateId: NO_CANDIDATE,
    note: 'Accord pour clôturer sans candidat.',
    actor: RESPONSABLE,
  });

  const recorded = recordFinalDecision({
    id: rec.id,
    note: 'Clôture officielle enregistrée.',
    actor: DRH,
  });
  assert.equal(recorded.status, 'closed');
  assert.equal(recorded.finalDecision.status, 'recorded');

  // Test additional evaluation preserves history on another step-9 recruitment
  resetRecruitmentStore();
  const rec2 = getWorkflowSnapshot().recruitments.find(
    (r) => r.currentStep === 9 && r.finalDecision?.status !== 'recorded',
  );
  const returnedRec = requestAdditionalEvaluation({
    id: rec2.id,
    reason: 'Vérifier les compétences SQL sur un cas pratique.',
    actor: DRH,
  });
  assert.equal(returnedRec.currentStep, 6);
  assert.ok(returnedRec.finalDecision.history.length >= 1);
});
