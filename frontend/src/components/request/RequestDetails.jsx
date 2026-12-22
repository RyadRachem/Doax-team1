import { useEffect, useState } from 'react';
import { backend, demo } from '../../services/agentApi.js';
import { REASONS, diffSnapshots, frDay } from '../../utils/requestDiff.js';
const frStamp = (iso) => (iso ? new Date(iso).toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Algiers' }) : '');

/** The request as the DRH reads it: every field the manager filled, nothing invented. */
export function RequestDetails({ rec }) {
  const positions = (rec.positions || []).map((p) => `${p.count || '?'} à ${p.location || 'lieu à préciser'}`).join(' · ');
  const rows = [
    ['Département', rec.department],
    ['Postes', positions],
    ['Prise de poste', frDay(rec.startDate)],
    ['Motif', REASONS[rec.reasonType] || rec.reasonType],
    ['Justification', rec.reasonDetail],
    ['Expérience requise', rec.experience],
    ['Langues', (rec.languages || []).join(', ')],
    ['Outils et technologies', (rec.tools || []).join(', ')],
  ].filter(([, v]) => v);
  const missions = String(rec.justification || '').split('\n').map((x) => x.trim()).filter(Boolean);
  return (
    <div className="rc-stack-sm" style={{ marginTop: 'var(--space-3)' }}>
      {rows.length ? (
        <dl className="rc-detail-grid">
          {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      ) : null}
      {missions.length ? (
        <div><strong>Missions</strong>
          <ul style={{ margin: '4px 0 0 18px' }}>{missions.map((m) => <li key={m}>{m}</li>)}</ul></div>
      ) : null}
      {rec.additionalInfo ? <div><strong>Informations complémentaires</strong><p style={{ margin: '4px 0 0' }}>{rec.additionalInfo}</p></div> : null}
    </div>
  );
}

/** Live mode: when the request was submitted more than once, show what changed in the latest version. */
/** Every submission of the request to HR (GET /requests/{id}/versions: manager and HR only). */
export function RequestHistory({ recId, refreshKey }) {
  const [versions, setVersions] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (demo) return undefined;
    const abort = new AbortController();
    backend(`/requests/${recId}/versions`, { signal: abort.signal })
      .then((rows) => { setVersions(rows || []); setError(''); })
      .catch((e) => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [recId, refreshKey]);
  if (demo) return null;
  if (error) return <p role="alert" className="rc-alert rc-alert--warning" style={{ margin: 0 }}>Historique indisponible : {error}</p>;
  if (!versions) return <p className="rc-muted">Chargement de l’historique…</p>;
  if (!versions.length) return <p className="rc-muted">La demande n’a pas encore été envoyée à la DRH.</p>;
  return (
    <table className="rc-table">
      <thead><tr><th>Version</th><th>Envoyée le</th><th>Par</th><th>Modifications</th></tr></thead>
      <tbody>{versions.map((v, i) => {
        const changes = i ? diffSnapshots(versions[i - 1].snapshot, v.snapshot) : [];
        return (
          <tr key={v.version_no}>
            <td>Version {v.version_no}</td>
            <td>{frStamp(v.submitted_at)}</td>
            <td>{v.author?.full_name || v.author?.name || '—'}</td>
            <td>{i === 0 ? 'Première soumission' : changes.length ? changes.map((c) => c.label).join(', ') : 'Aucun champ modifié'}</td>
          </tr>
        );
      })}</tbody>
    </table>
  );
}

export function RequestVersionDiff({ recId, refreshKey }) {
  const [versions, setVersions] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (demo) return undefined;
    const abort = new AbortController();
    backend(`/requests/${recId}/versions`, { signal: abort.signal })
      .then((rows) => { setVersions(rows || []); setError(''); })
      .catch((e) => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [recId, refreshKey]);
  if (demo) return null;
  if (error) return <p role="alert" className="rc-alert rc-alert--warning" style={{ margin: 0 }}>Historique des versions indisponible : {error}</p>;
  if (!versions || versions.length < 2) return null;
  const [prev, last] = versions.slice(-2);
  const changes = diffSnapshots(prev.snapshot, last.snapshot);
  return (
    <div className="rc-version-diff" aria-label="Modifications depuis la version précédente">
      <strong>Version {last.version_no} — modifications depuis la version {prev.version_no}</strong>
      <span className="rc-muted"> · soumise le {frStamp(last.submitted_at)}</span>
      {changes.length === 0 ? <p className="rc-muted" style={{ margin: '4px 0 0' }}>Aucun champ modifié : la demande a été resoumise telle quelle.</p> : (
        <table className="rc-table" style={{ marginTop: 6 }}>
          <thead><tr><th>Champ</th><th>Avant</th><th>Maintenant</th></tr></thead>
          <tbody>{changes.map((c) => (
            <tr key={c.key}><td>{c.label}</td><td className="rc-diff-before">{c.before}</td><td className="rc-diff-after">{c.after}</td></tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}
