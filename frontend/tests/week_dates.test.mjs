import test from 'node:test';
import assert from 'node:assert/strict';
import { addDays, weekStartOf, workingDays } from '../src/utils/week.js';
import { frDay } from '../src/utils/frDate.js';

test('working week runs Sunday to Thursday, across months and years', () => {
  assert.equal(weekStartOf('2026-12-22'), '2026-12-20');
  assert.equal(weekStartOf('2026-12-20'), '2026-12-20');
  assert.equal(weekStartOf('2027-01-02'), '2026-12-27');
  assert.deepEqual(workingDays('2026-12-27'), ['2026-12-27', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31']);
  assert.equal(addDays('2027-01-03', -7), '2026-12-27');
});

test('French day labels, unchanged when the value is not a calendar day', () => {
  assert.equal(frDay('2026-12-27'), 'dim. 27 déc. 2026');
  assert.equal(frDay('2027-01-03'), 'dim. 3 janv. 2027');
  assert.equal(frDay('Demain'), 'Demain');
  assert.equal(frDay(null), '');
});
