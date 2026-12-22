import { backend } from '../agentApi.js';
import { allPages, day, stamp, toInstant } from './data.js';
import { addDays } from '../../utils/week.js';

/* Week calendar of the internal evaluator: Sunday to Thursday, Africa/Algiers. */

export { addDays, weekStartOf, workingDays } from '../../utils/week.js';
export const todayInAlgiers = () => day(new Date().toISOString());

function block(start, end, status) {
  const [d, from] = stamp(start).split(' ');
  return { day: d, start: from, end: stamp(end).split(' ')[1], status };
}

/**
 * Every assessor with the windows they declared and their busy blocks for the week. The evaluator sees busy
 * blocks as time and status only: no candidate and no interview details (backend rule).
 */
export async function loadAssessorWeek(days) {
  const from = toInstant(days[0], '00:00');
  const to = toInstant(addDays(days[days.length - 1], 1), '00:00');
  const assessors = await allPages('/evaluation/assessors');
  return Promise.all(assessors.map(async (a) => {
    const busy = await backend(`/evaluator/assessors/${a.id}/calendar?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`);
    return {
      id: a.id,
      name: a.full_name,
      skills: (a.skills || []).map((s) => s.label),
      windows: (a.availabilities || []).map((w) => block(w.starts_at, w.ends_at, 'available')).filter((b) => days.includes(b.day)),
      busy: (busy || []).map((b) => block(b.start, b.end, b.status)).filter((b) => days.includes(b.day)),
    };
  }));
}
