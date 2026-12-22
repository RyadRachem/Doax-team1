// Calendar days as "YYYY-MM-DD" strings (already in Africa/Algiers): no time zone arithmetic involved.
const DAY_MS = 86400000;
const parse = (d) => { const [y, m, dd] = d.split('-').map(Number); return Date.UTC(y, m - 1, dd); };
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

export const addDays = (d, n) => iso(parse(d) + n * DAY_MS);
/** The Sunday that starts the working week (Sunday to Thursday) containing this day. */
export const weekStartOf = (d) => addDays(d, -new Date(parse(d)).getUTCDay());
export const workingDays = (sunday) => [0, 1, 2, 3, 4].map((n) => addDays(sunday, n));
