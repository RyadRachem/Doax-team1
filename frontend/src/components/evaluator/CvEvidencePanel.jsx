import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, FileSearch } from 'lucide-react';
import { Card } from '../Card.jsx';
import { StatusBadge } from '../StatusBadge.jsx';
import { backend } from '../../services/agentApi.js';
import { allPages } from '../../services/live/data.js';
import {
  CHECK_STATUS, EVIDENCE_KIND, cvSearchStatus, explainGaps, requirementGroups, requirementsQuestion,
} from '../../services/live/cvSearch.js';

/*
 * Internal evaluator (and assessor), stage 7: the agent checks a shortlisted candidate's analysed CV
 * against the manager's requirements ("why not" tool) and cites the passages. The backend decides who
 * may be read (GET /requests/{id}/agent-access: the shortlisted applications of this job); the full CV
 * file stays with HR, the manager and the recruiter.
 */
export function CvEvidencePanel({ recruitments }) {
  const jobs = useMemo(
    () => recruitments.filter((r) => r.backendStatus === 'approved' && r.currentStep === 7),
    [recruitments],
  );
  const [jobId, setJobId] = useState('');
  const requestId = jobId || jobs[0]?.id || '';
  const rec = jobs.find((j) => j.id === requestId);
  const [loaded, setLoaded] = useState(null); // {id, status} or {id, error}
  const [names, setNames] = useState({});
  const [pick, setPick] = useState('');
  const [result, setResult] = useState(null); // {key, checks} or {key, error}

  useEffect(() => {
    let on = true;
    // Candidate names: the evaluator's interviews and the shortlisted applications still to schedule.
    Promise.all([
      allPages('/evaluation/interviews').catch(() => []),
      backend('/evaluation/dashboard').catch(() => null),
    ]).then(([rows, dash]) => {
      if (!on) return;
      const out = {};
      for (const iv of rows) if (iv.application_id) out[iv.application_id] = iv.candidate?.full_name || out[iv.application_id];
      for (const a of dash?.to_schedule || []) out[a.id] = a.candidate?.full_name || out[a.id];
      setNames(out);
    });
    return () => { on = false; };
  }, []);

  useEffect(() => {
    if (!requestId) return undefined;
    let on = true;
    cvSearchStatus(requestId).then(
      (status) => { if (on) setLoaded({ id: requestId, status }); },
      (error) => { if (on) setLoaded({ id: requestId, error: error.message }); },
    );
    return () => { on = false; };
  }, [requestId]);

  const state = loaded?.id === requestId ? loaded : null;
  const status = state?.status;
  const apps = useMemo(() => (status?.applications || []).map((a) => a.application_id), [status]);
  const groups = status?.tools?.includes('why_not') ? requirementGroups(rec, status.searchable_skills) : null;
  const question = groups ? requirementsQuestion(groups) : '';
  const applicationId = apps.includes(pick) ? pick : apps[0] || '';
  const key = `${requestId}:${applicationId}:${question}`;

  useEffect(() => {
    if (!question || !applicationId) return undefined;
    let on = true;
    explainGaps({ requestId, applicationId, question }).then(
      (out) => { if (on) setResult({ key, checks: out.results?.[0]?.checks || [] }); },
      (error) => { if (on) setResult({ key, error: error.message }); },
    );
    return () => { on = false; };
  }, [requestId, applicationId, question, key]);

  const shown = result?.key === key ? result : null;

  return (
    <Card>
      <div className="rc-row-between" style={{ marginBottom: 'var(--space-3)', flexWrap: 'wrap', gap: 'var(--space-2)' }}>
        <h2 className="rc-row"><FileSearch size={18} aria-hidden="true" /> Preuves du CV (agent)</h2>
        {jobs.length ? (
          <select className="rc-select-inline" value={requestId} aria-label="Recrutement"
            onChange={(e) => { setJobId(e.target.value); setPick(''); }}>
            {jobs.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
          </select>
        ) : null}
      </div>

      {!jobs.length ? (
        <p className="rc-muted">Aucun recrutement en phase d&apos;évaluation (étape 7) ne vous est affecté.</p>
      ) : !state ? (
        <p className="rc-muted">Chargement…</p>
      ) : state.error ? (
        <div className="rc-alert rc-alert--warning" role="alert"><AlertCircle size={14} aria-hidden="true" /><span>{state.error}</span></div>
      ) : !status.tools.includes('why_not') ? (
        <p className="rc-muted">Aucun candidat présélectionné à vérifier pour ce recrutement.</p>
      ) : (
        <div className="rc-stack-sm">
          <div className="rc-row" style={{ flexWrap: 'wrap', gap: 'var(--space-2)' }}>
            <select className="rc-select-inline" value={applicationId} aria-label="Candidat présélectionné"
              onChange={(e) => setPick(e.target.value)}>
              {apps.map((id) => <option key={id} value={id}>{names[id] || 'Candidat présélectionné'}</option>)}
            </select>
            <span className="rc-muted">
              {groups.must.length ? <>Indispensables : <strong>{groups.must.join(', ')}</strong></> : 'Aucune indispensable vérifiable'}
              {groups.plus.length ? <> · un plus : <strong>{groups.plus.join(', ')}</strong></> : null}
            </span>
          </div>
          {groups.unverifiable.length ? (
            <p className="rc-muted">À vérifier en entretien (non vérifiable automatiquement) : {groups.unverifiable.join(', ')}.</p>
          ) : null}

          {!question ? (
            <p className="rc-muted">Aucune exigence du poste n&apos;est vérifiable automatiquement dans un CV.</p>
          ) : !shown ? (
            <p className="rc-muted">Lecture du CV analysé…</p>
          ) : shown.error ? (
            <div className="rc-alert rc-alert--warning" role="alert"><AlertCircle size={14} aria-hidden="true" /><span>{shown.error}</span></div>
          ) : (
            <ul className="rc-stack-sm" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {shown.checks.map((c) => (
                <li key={c.skill} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius)', padding: 'var(--space-3)' }}>
                  <div className="rc-row" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <strong>{c.skill}</strong>
                    <StatusBadge tone={CHECK_STATUS[c.status]?.tone} label={CHECK_STATUS[c.status]?.label || c.status} size="sm" />
                    {c.evidence_kind ? <span className="rc-pill">{EVIDENCE_KIND[c.evidence_kind] || c.evidence_kind}</span> : null}
                  </div>
                  {c.citation ? (
                    <blockquote className="rc-evidence__quote" style={{ margin: '8px 0 0' }}>
                      « {c.citation.quotation} »
                      <footer>Page {c.citation.page}</footer>
                    </blockquote>
                  ) : <p className="rc-muted" style={{ margin: '6px 0 0' }}>Aucun passage du CV ne documente {c.skill} : à explorer en entretien.</p>}
                </li>
              ))}
            </ul>
          )}
          <p className="rc-muted">Une compétence non documentée dans le CV n&apos;est pas une compétence absente.</p>
        </div>
      )}
    </Card>
  );
}
