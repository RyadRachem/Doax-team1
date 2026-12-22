import test from 'node:test';
import assert from 'node:assert/strict';

import { diffSnapshots } from '../src/utils/requestDiff.js';

const v1 = {
  title: 'Analyste BI', reason: 'workload', start_date: '2027-03-01', responsibilities: 'Tableaux de bord',
  languages: ['français'], tools: [], positions: [{ location: 'Alger', count: 1 }],
  skills: [{ name: 'SQL', category: 'must' }, { name: 'Excel', category: 'nice' }],
};

test('resubmission: changed fields and skill changes are listed, unchanged ones are not', () => {
  const v2 = { ...v1, start_date: '2027-04-01', tools: ['Power BI'],
    skills: [{ name: 'sql', category: 'learnable' }, { name: 'Python', category: 'must' }] };
  const changes = diffSnapshots(v1, v2);
  const labels = changes.map((c) => c.label);
  assert.ok(labels.includes('Date de début'));
  assert.ok(labels.includes('Outils et technologies'));
  assert.ok(!labels.includes('Intitulé'));
  assert.deepEqual(changes.find((c) => c.label === 'Compétence « sql »'),
    { key: 'skill~sql', label: 'Compétence « sql »', before: 'Indispensable à l’arrivée', after: 'Acquérable après l’embauche' });
  assert.ok(changes.some((c) => c.label === 'Compétence ajoutée' && c.after.startsWith('Python')));
  assert.ok(changes.some((c) => c.label === 'Compétence retirée' && c.before.startsWith('Excel')));
});

test('identical snapshots give no change', () => {
  assert.deepEqual(diffSnapshots(v1, structuredClone(v1)), []);
});

test('a different apostrophe is not reported as a change', () => {
  assert.deepEqual(diffSnapshots({ ...v1, reason: "Surcroît d'activité" }, { ...v1, reason: 'Surcroît d’activité' }), []);
});
