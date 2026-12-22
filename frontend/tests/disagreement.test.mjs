import test from 'node:test';
import assert from 'node:assert/strict';

import { analyseDisagreement } from '../src/utils/disagreement.js';

const sheet = (candidateId, evaluatorName, scores, recommendation = '', status = 'submitted') => ({
  candidateId, evaluatorName, status, recommendation,
  criteria: Object.entries(scores).map(([name, score]) => ({ name, score, observation: `obs ${evaluatorName}` })),
});

test('flags a skill whose submitted scores differ by 2 points or more, citing each evaluator', () => {
  const out = analyseDisagreement({
    candidates: [{ id: 'a1' }],
    evaluations: [
      sheet('a1', 'Évaluateur 1', { SQL: 5, Communication: 3 }, 'Favorable'),
      sheet('a1', 'Évaluateur 2', { SQL: 2, Communication: 3 }),
      sheet('a1', 'Brouillon', { SQL: 1 }, '', 'draft'), // drafts are not evidence
    ],
  });
  const [c] = out.candidates;
  assert.equal(c.skills[0].name, 'SQL');
  assert.equal(c.skills[0].spread, 3);
  assert.equal(c.skills[0].divergent, true);
  assert.deepEqual(c.skills[0].scores.map((s) => s.evaluator), ['Évaluateur 1', 'Évaluateur 2']);
  assert.equal(c.skills[1].divergent, false);
  assert.deepEqual(c.recommendations, [{ evaluator: 'Évaluateur 1', text: 'Favorable' }]);
  // No vote, ranking or winner is produced.
  assert.deepEqual(Object.keys(out).sort(), ['candidates', 'positions']);
});

test('deciders positions come from their own statements, with the proposer resolved from approvals', () => {
  const out = analyseDisagreement({
    candidates: [],
    decision: { proposed_by: 'u-hr', hr_validated_by: 'u-hr', manager_validated_by: null, status: 'refused',
      justification: 'Meilleure maîtrise SQL', refusal_reason: 'Communication insuffisante en entretien' },
  });
  assert.deepEqual(out.positions, [
    { side: 'DRH', text: 'Meilleure maîtrise SQL', source: 'motivation de la proposition' },
    { side: 'Responsable', text: 'Communication insuffisante en entretien', source: 'motif du refus' },
  ]);
});
