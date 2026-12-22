import test from 'node:test';
import assert from 'node:assert/strict';

import { notificationPath, notificationTitle } from '../src/services/notificationLinks.js';

test('every backend notification kind has a French title', () => {
  const kinds = [
    'application_received', 'assessor_withdrew', 'assignment_created', 'complementary_evaluation',
    'decision_recorded', 'decision_refused', 'decision_to_validate', 'decision_validated',
    'evaluations_complete', 'interview_invited', 'interview_proposed', 'opinion_given', 'opinion_requested',
    'proposal_accepted', 'proposal_declined', 'request_comment', 'reschedule_requested', 'shortlist_ready',
    'synthesis_forwarded',
    ...['request', 'posting', 'strategy'].flatMap((e) => ['submitted', 'approved', 'returned', 'rejected'].map((s) => `${e}_${s}`)),
    'request_cancelled', 'request_closed',
  ];
  for (const kind of kinds) assert.notEqual(notificationTitle(kind), kind.replace(/_/g, ' '), kind);
  assert.equal(notificationTitle('unknown_kind'), 'unknown kind');
});

test('links depend on the role that receives the notification', () => {
  const comment = { kind: 'request_comment', entity_type: 'request', entity_id: 'r1' };
  assert.equal(notificationPath(comment, 'responsable'), '/mes-demandes');
  assert.equal(notificationPath(comment, 'drh'), '/demandes');
  assert.equal(notificationPath({ kind: 'decision_to_validate', entity_type: 'decision', entity_id: 'd1' }, 'drh'), '/decisions-finales');
  assert.equal(notificationPath({ kind: 'opinion_requested', entity_type: 'opinion', entity_id: 'o1' }, 'responsable'), '/preselections');
  assert.equal(notificationPath({ kind: 'opinion_given', entity_type: 'opinion', entity_id: 'o1' }, 'recruteur'), '/candidatures');
  assert.equal(notificationPath({ kind: 'interview_invited', entity_type: 'interview', entity_id: 'i1' }, 'evaluateur_operationnel'), '/mes-entretiens');
  assert.equal(notificationPath({ kind: 'assessor_withdrew', entity_type: 'interview', entity_id: 'i1' }, 'evaluateur_interne'), '/planning');
  assert.equal(notificationPath({ kind: 'posting_submitted', entity_type: 'posting', entity_id: 'p1' }, 'drh'), '/offres-et-strategies');
  assert.equal(notificationPath({ kind: 'request_closed', entity_type: 'request', entity_id: 'r9' }, 'recruteur'), '/recrutements/r9');
  // A kind with no page for that role falls back to the recruitment file, then to the dashboard.
  assert.equal(notificationPath({ kind: 'evaluations_complete', entity_type: 'request', entity_id: 'r2' }, 'drh'), '/recrutements/r2');
  assert.equal(notificationPath({ kind: 'reschedule_requested', entity_type: 'reschedule_request', entity_id: 'x' }, 'drh'), '/tableau-de-bord');
});
