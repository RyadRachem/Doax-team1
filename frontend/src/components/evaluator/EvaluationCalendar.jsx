import { useEffect, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react';
import { Card } from '../Card.jsx';
import { frDay } from '../../utils/frDate.js';
import { addDays, loadAssessorWeek, todayInAlgiers, weekStartOf, workingDays } from '../../services/live/calendar.js';

const BUSY_LABEL = { unavailable: 'Indisponible' };
const INTERVIEW_CLASS = { needs_rescheduling: 'danger', cancelled: 'muted', completed: 'muted', confirmed: 'ok' };

const endOf = (time, minutes) => {
  const [h, m] = String(time || '00:00').split(':').map(Number);
  const total = h * 60 + m + Number(minutes || 0);
  return `${String(Math.floor(total / 60) % 24).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
};

/**
 * Week view for the internal evaluator: the interviews of their recruitments, then one row per assessor with the
 * windows they declared and the time they are already busy. Read only: changes go through the assistant, which
 * prepares a proposal that a person confirms.
 */
export function EvaluationCalendar({ interviews }) {
  const [week, setWeek] = useState(() => weekStartOf(todayInAlgiers()));
  const [attempt, setAttempt] = useState(0);
  const [onlyActive, setOnlyActive] = useState(true);
  const [state, setState] = useState({ key: '', rows: null, error: '' });
  const days = workingDays(week);
  const key = `${week}:${attempt}`;

  useEffect(() => {
    let alive = true;
    loadAssessorWeek(workingDays(week)).then(
      (rows) => alive && setState({ key: `${week}:${attempt}`, rows, error: '' }),
      (err) => alive && setState({ key: `${week}:${attempt}`, rows: null, error: err?.message || 'Calendrier indisponible.' }),
    );
    return () => { alive = false; };
  }, [week, attempt]);

  const loading = state.key !== key;
  const byDay = new Map(days.map((d) => [d, []]));
  for (const iv of interviews || []) if (byDay.has(iv.date)) byDay.get(iv.date).push(iv);
  for (const list of byDay.values()) list.sort((a, b) => String(a.time).localeCompare(String(b.time)));
  const rows = (state.rows || []).filter((r) => !onlyActive || r.windows.length || r.busy.length)
    .sort((a, b) => a.name.localeCompare(b.name, 'fr'));
  const thisWeek = weekStartOf(todayInAlgiers());

  return (
    <Card className="rc-cal">
      <div className="rc-row-between rc-cal__head">
        <h2 className="rc-row"><CalendarDays size={18} aria-hidden="true" /> Calendrier des évaluations</h2>
        <div className="rc-row">
          <button type="button" className="rc-btn-icon" aria-label="Semaine précédente" onClick={() => setWeek(addDays(week, -7))}>
            <ChevronLeft size={16} aria-hidden="true" />
          </button>
          <strong>Semaine du {frDay(days[0])}</strong>
          <button type="button" className="rc-btn-icon" aria-label="Semaine suivante" onClick={() => setWeek(addDays(week, 7))}>
            <ChevronRight size={16} aria-hidden="true" />
          </button>
          {week !== thisWeek ? (
            <button type="button" className="rc-link" onClick={() => setWeek(thisWeek)}>Cette semaine</button>
          ) : null}
        </div>
      </div>
      <p className="rc-muted">
        Heure d’Alger, du dimanche au jeudi. Les disponibilités déclarées couvrent les 14 prochains jours. Pour
        planifier ou replanifier, demandez à l’assistant : il prépare une proposition que vous confirmez.
      </p>
      <div className="rc-cal__scroll">
        <table className="rc-cal__table">
          <thead>
            <tr><th scope="col">&nbsp;</th>{days.map((d) => <th key={d} scope="col">{frDay(d)}</th>)}</tr>
          </thead>
          <tbody>
            <tr className="rc-cal__interviews">
              <th scope="row">Entretiens</th>
              {days.map((d) => (
                <td key={d}>
                  {byDay.get(d).length ? byDay.get(d).map((iv) => (
                    <div key={iv.id} className={`rc-cal__chip rc-cal__chip--${INTERVIEW_CLASS[iv.status] || 'plan'}`}
                      title={[iv.candidateName, iv.type, iv.evaluators?.join(', ')].filter(Boolean).join(' · ')}>
                      <strong>{iv.time}–{endOf(iv.time, iv.durationMinutes)}</strong> {iv.candidateName || 'Candidat'}
                      {iv.evaluators?.length ? <span className="rc-cal__who">{iv.evaluators.join(', ')}</span> : null}
                      {iv.hasConflict ? <span className="rc-cal__who">À reprogrammer</span> : null}
                    </div>
                  )) : <span className="rc-muted">—</span>}
                </td>
              ))}
            </tr>
            {loading ? (
              <tr><td colSpan={days.length + 1} className="rc-muted">Chargement des évaluateurs…</td></tr>
            ) : null}
            {!loading && state.error ? (
              <tr>
                <td colSpan={days.length + 1}>
                  <div className="rc-alert rc-alert--warning rc-row-between">
                    <span>Calendrier des évaluateurs indisponible : {state.error}</span>
                    <button type="button" className="rc-link" onClick={() => setAttempt((n) => n + 1)}>
                      <RefreshCw size={14} aria-hidden="true" /> Réessayer
                    </button>
                  </div>
                </td>
              </tr>
            ) : null}
            {!loading && !state.error && !rows.length ? (
              <tr><td colSpan={days.length + 1} className="rc-muted">Aucun évaluateur disponible ou occupé cette semaine.</td></tr>
            ) : null}
            {!loading && rows.map((r) => (
              <tr key={r.id}>
                <th scope="row">
                  {r.name}
                  {r.skills.length ? <span className="rc-cal__who">{r.skills.join(', ')}</span> : null}
                </th>
                {days.map((d) => {
                  const free = r.windows.filter((w) => w.day === d);
                  const busy = r.busy.filter((b) => b.day === d);
                  return (
                    <td key={d}>
                      {free.map((w) => (
                        <div key={`f${w.start}`} className="rc-cal__chip rc-cal__chip--free">Disponible {w.start}–{w.end}</div>
                      ))}
                      {busy.map((b) => (
                        <div key={`b${b.start}${b.status}`} className="rc-cal__chip rc-cal__chip--busy">
                          {BUSY_LABEL[b.status] || 'Entretien'} {b.start}–{b.end}
                        </div>
                      ))}
                      {!free.length && !busy.length ? <span className="rc-muted">—</span> : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <label className="rc-row rc-muted">
        <input type="checkbox" checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)} />
        Masquer les évaluateurs sans disponibilité ni entretien cette semaine
      </label>
    </Card>
  );
}
