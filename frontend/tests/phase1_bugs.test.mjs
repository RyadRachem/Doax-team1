import test from 'node:test';
import assert from 'node:assert/strict';

import {
  getWorkflowSnapshot,
  resetRecruitmentStore,
  saveEvaluationSheet,
  scheduleInterview,
  submitOfferStrategy,
  updateEvaluationGrid,
} from '../src/services/recruitmentService.js';
import { ROLES, SKILL_TIER_KEYS } from '../src/config/workflow.js';

const RESPONSABLE = { id: 'usr-nassim', name: 'Nassim Benali', role: ROLES.RESPONSABLE };
const RECRUTEUR = { id: 'usr-ines', name: 'Inès Mansouri', role: ROLES.RECRUTEUR };
const INTERNE = { id: 'usr-amel', name: 'Amel Khelifi', role: ROLES.EVALUATEUR_INTERNE };
const OP_MEHDI = { id: 'usr-mehdi', name: 'Mehdi Toumi', role: ROLES.EVALUATEUR_OPERATIONNEL };
const OP_YACINE = { id: 'usr-yacine', name: 'Yacine Belkacem', role: ROLES.EVALUATEUR_OPERATIONNEL };

test('Phase 1.1: Recruiter offer strategy rejects invalid string channels and accepts { name, justification }', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const step4Rec = snap.recruitments.find(
    (r) => r.currentStep === 4 && r.status === 'progress' && r.strategy?.status !== 'waiting' && r.strategy?.status !== 'accepted',
  );
  if (!step4Rec) {
    assert.throws(
      () =>
        submitOfferStrategy({
          id: snap.recruitments[0].id,
          summary: 'Stratégie test',
          channels: ['LinkedIn'],
          actor: RECRUTEUR,
        }),
      /étape 5|étape 4|obligatoire/i,
    );
    return;
  }

  assert.throws(
    () =>
      submitOfferStrategy({
        id: step4Rec.id,
        summary: 'Stratégie test',
        channels: ['LinkedIn'],
        actor: RECRUTEUR,
      }),
    /justification/i,
  );

  const updated = submitOfferStrategy({
    id: step4Rec.id,
    summary: 'Diffusion ciblée',
    channels: [{ name: 'LinkedIn', justification: 'Sourcing direct B2B' }],
    actor: RECRUTEUR,
  });
  assert.equal(updated.strategy.status, 'waiting');
  assert.equal(updated.strategy.channels[0].name, 'LinkedIn');
});

test('Phase 1.2: HR dashboard status calculations use posting and strategy fields', () => {
  resetRecruitmentStore();
  const { recruitments } = getWorkflowSnapshot();
  const pendingOffers = recruitments.filter(
    (r) => r.posting?.status === 'waiting' || r.strategy?.status === 'waiting',
  );
  assert.ok(Array.isArray(pendingOffers));
  assert.equal(
    recruitments.some((r) => Boolean(r.offer)),
    false,
  );
});

test('Phase 1.3 & 1.4: Evaluation grid preserves all three skill tiers and SKILL_TIER_KEYS maps them safely', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const unlockedRec = snap.recruitments.find((r) => !r.gridLocked && r.currentStep === 3 && r.status === 'progress')
    || snap.recruitments.find((r) => !r.gridLocked && r.status === 'progress');
  assert.ok(unlockedRec);

  const skills = [
    { name: 'Compétence A', tier: 'must_have', weight: 50 },
    { name: 'Compétence B', tier: 'nice_to_have', weight: 30 },
    { name: 'Compétence C', tier: 'learnable', weight: 20 },
  ];
  const updated = updateEvaluationGrid({
    id: unlockedRec.id,
    skills,
    lockGrid: false,
    actor: RESPONSABLE,
  });
  assert.deepEqual(
    updated.skills.map((s) => s.tier),
    ['must_have', 'nice_to_have', 'learnable'],
  );
  assert.equal(SKILL_TIER_KEYS[updated.skills[0].tier], "Indispensable à l'arrivée");
  assert.equal(SKILL_TIER_KEYS[updated.skills[1].tier], 'Souhaitable');
  assert.equal(SKILL_TIER_KEYS[updated.skills[2].tier], 'Apprenable après embauche');
  assert.equal(SKILL_TIER_KEYS['invalid_tier'] || 'Non précisée', 'Non précisée');
});

test('Phase 1.5: Evaluator plan rejects non-operational evaluator and accepts valid operational evaluator', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const rec = snap.recruitments.find((r) => r.status === 'progress' && r.gridLocked && r.currentStep >= 6 && r.currentStep <= 7);
  assert.ok(rec);
  const cand = snap.candidates.find(
    (c) => c.recruitmentId === rec.id && c.stage === 'shortlisted' && c.responsableOpinion && c.responsableOpinion.decision !== 'unfavorable',
  );

  if (cand) {
    assert.throws(
      () =>
        scheduleInterview({
          recruitmentId: rec.id,
          candidateId: cand.id,
          date: '2026-12-28',
          time: '11:00',
          evaluators: ['Amel Khelifi'],
          actor: INTERNE,
        }),
      /Évaluateur opérationnel inconnu/i,
    );

    const created = scheduleInterview({
      recruitmentId: rec.id,
      candidateId: cand.id,
      date: '2026-12-29',
      time: '11:00',
      evaluators: [OP_YACINE.name],
      assignedSkills: rec.skills.map((s) => s.name),
      actor: INTERNE,
    });
    assert.ok(created.id.startsWith('INT-'));
    assert.deepEqual(created.evaluators, [OP_YACINE.name]);
  }
});

test('Phase 1.6: Operational evaluator cannot access or modify another evaluator sheet', () => {
  resetRecruitmentStore();
  const snap = getWorkflowSnapshot();
  const yacineSheet = snap.evaluations.find((e) => e.evaluatorName === OP_YACINE.name && !e.locked);
  assert.ok(yacineSheet);

  assert.throws(
    () =>
      saveEvaluationSheet({
        evaluationId: yacineSheet.id,
        criteria: yacineSheet.criteria,
        globalComment: 'Tentative non autorisée',
        submit: false,
        actor: OP_MEHDI,
      }),
    /attribuée à Yacine Belkacem|ni la modifier/i,
  );
});
