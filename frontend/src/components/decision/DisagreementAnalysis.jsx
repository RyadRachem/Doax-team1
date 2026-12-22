import { useMemo, useState } from 'react';
import { Scale } from 'lucide-react';
import { analyseDisagreement } from '../../utils/disagreement.js';

/**
 * Stage 9: where the evaluators and the two deciders disagree. Every line cites its source (an evaluator's
 * submitted sheet, or a side's own proposal or refusal). It counts nothing as a vote and names no winner.
 */
export function DisagreementAnalysis({ candidates, evaluations, decision, nameOf }) {
  const [open, setOpen] = useState(false);
  const result = useMemo(() => analyseDisagreement({ candidates, evaluations, decision }), [candidates, evaluations, decision]);
  if (!result.candidates.length && !result.positions.length) return null;
  const flagged = result.candidates.reduce((n, c) => n + c.skills.filter((s) => s.divergent).length, 0);
  return (
    <div className="rc-evidence__why" style={{ background: 'var(--bg)' }}>
      <button type="button" className="rc-link" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', font: 'inherit', fontWeight: 600 }}>
        <Scale size={14} aria-hidden="true" /> Analyse des désaccords
        {` — ${flagged} écart(s) d’évaluation${result.positions.length ? ', positions des décideurs' : ''}`}
      </button>
      {open ? (
        <div className="rc-stack-sm" style={{ marginTop: 8 }}>
          <p className="rc-muted" style={{ margin: 0 }}>
            Calculée à partir des fiches soumises et des positions enregistrées. Aucun vote, aucune recommandation : la décision reste celle de la DRH et du responsable.
          </p>
          {result.positions.length ? (
            <div>
              <strong>Positions des décideurs</strong>
              <ul>{result.positions.map((p) => <li key={p.side}>{p.side} : {p.text} <span className="rc-muted">(source : {p.source})</span></li>)}</ul>
            </div>
          ) : null}
          {result.candidates.map((c) => (
            <div key={c.id}>
              <strong>{nameOf(c.id)}</strong>
              {c.skills.length ? (
                <table className="rc-table" style={{ marginTop: 4 }}>
                  <thead><tr><th>Critère</th><th>Notes par évaluateur</th><th>Écart</th></tr></thead>
                  <tbody>{c.skills.map((s) => (
                    <tr key={s.name}>
                      <td>{s.name}</td>
                      <td>{s.scores.map((x) => (
                        <div key={x.evaluator}>{x.evaluator} : {x.score}{x.observation ? ` — « ${x.observation} »` : ''}</div>
                      ))}</td>
                      <td>{s.divergent ? <strong>{s.spread} point(s) — à arbitrer</strong> : `${s.spread} point(s)`}</td>
                    </tr>
                  ))}</tbody>
                </table>
              ) : <p className="rc-muted">Aucune fiche soumise : rien à comparer.</p>}
              {c.recommendations.length ? (
                <ul>{c.recommendations.map((r) => <li key={r.evaluator}>{r.evaluator} recommande : {r.text}</li>)}</ul>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
