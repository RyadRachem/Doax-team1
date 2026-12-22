import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Columns3, FileText, Filter, HelpCircle, MessageSquare, RefreshCw, Search, UserCheck, XCircle } from 'lucide-react';
import { Card } from '../Card.jsx';
import { Button } from '../Button.jsx';
import { StatusBadge } from '../StatusBadge.jsx';
import { useToast } from '../useToast.js';
import { APPLICATION_STAGES, REJECTION_REASON_CODES } from '../../config/workflow.js';
import { rejectCandidate, requestManagerOpinion, shortlistCandidate } from '../../services/recruitmentService.js';
import {
  CHECK_STATUS, EVIDENCE_KIND, cvSearchStatus, cvSearchSync, cvState, explainGaps, openCv, questionFor,
  requirementGroups, requirementsQuestion, searchEvidence,
} from '../../services/live/cvSearch.js';

const GAP_NOTE = 'Ces lacunes concernent le CV, pas les capacités de la personne : une compétence non documentée n’est pas une compétence absente.';

function evidenceLine(check) {
  const extra = [check.evidence_kind && EVIDENCE_KIND[check.evidence_kind], check.citation && `page ${check.citation.page}`]
    .filter(Boolean).join(', ');
  return `${check.skill} — ${CHECK_STATUS[check.status]?.label || check.status}${extra ? ` (${extra})` : ''}`;
}

function Quote({ check }) {
  if (!check.citation) return <p className="rc-muted rc-evidence__none">Aucun passage du CV ne documente {check.skill}.</p>;
  return (
    <blockquote className="rc-evidence__quote">
      « {check.citation.quotation} »
      <footer>Page {check.citation.page}{check.evidence_kind ? ` · ${EVIDENCE_KIND[check.evidence_kind]}` : ''}</footer>
    </blockquote>
  );
}

function ResultCard({ row, cand, requestId, question, compared, onCompare }) {
  const { showToast } = useToast();
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState(null);
  const [panel, setPanel] = useState('');
  const [text, setText] = useState('');
  const [code, setCode] = useState(REJECTION_REASON_CODES[0].code);
  const name = cand?.name || 'Candidature';
  const stage = cand ? APPLICATION_STAGES[cand.stage] : null;
  const cited = row.checks.filter((c) => c.citation);
  // Opinion, shortlist and reject exist only before the screening decision (backend: UNDECIDED statuses).
  const decided = Boolean(cand) && !['received', 'review', 'incomplete'].includes(cand.stage);

  function show(next) {
    setPanel((cur) => (cur === next ? '' : next));
    if (next === 'shortlist') setText(`Preuves CV vérifiées : ${cited.map(evidenceLine).join(' ; ')}.`);
    if (next === 'opinion') setText(`Pouvez-vous donner votre avis sur ${name} ? Preuves CV : ${cited.map(evidenceLine).join(' ; ')}.`);
    if (next === 'reject') setText('');
  }

  async function explain() {
    try {
      const out = await explainGaps({ requestId, applicationId: row.application_id, question });
      setWhy(out.results?.[0]?.checks || []);
    } catch (error) {
      showToast({ message: error.message, tone: 'error' });
    }
  }

  async function confirm() {
    const value = text.trim();
    if (!value) {
      showToast({ message: panel === 'reject' ? 'Un motif de rejet explicite est obligatoire.' : 'Le texte est obligatoire.', tone: 'error' });
      return;
    }
    try {
      if (panel === 'shortlist') await shortlistCandidate({ candidateId: row.application_id, justification: value });
      if (panel === 'reject') await rejectCandidate({ candidateId: row.application_id, rejectionCode: code, rejectionReason: value });
      if (panel === 'opinion') await requestManagerOpinion({ candidateId: row.application_id, question: value });
      showToast({ message: { shortlist: `${name} présélectionné(e).`, reject: `Candidature de ${name} écartée avec motif.`,
        opinion: `Avis demandé au responsable pour ${name}.` }[panel], tone: 'success' });
      setPanel('');
    } catch (error) {
      showToast({ message: error.message, tone: 'error' });
    }
  }

  return (
    <article className="rc-evidence__card">
      <div className="rc-row-between">
        <strong>{name}</strong>
        <div className="rc-row" style={{ gap: 8 }}>
          {stage ? <StatusBadge status={stage.badge} label={stage.label} /> : null}
          <label className="rc-row rc-evidence__compare">
            <input type="checkbox" checked={compared} onChange={onCompare} /> <Columns3 size={14} aria-hidden="true" /> Comparer
          </label>
        </div>
      </div>
      <ul className="rc-evidence__checks">
        {row.checks.map((c) => (
          <li key={c.skill}>
            <span>{c.skill}</span>
            <StatusBadge tone={CHECK_STATUS[c.status]?.tone} label={CHECK_STATUS[c.status]?.label || c.status} size="sm" />
            {c.evidence_kind ? <span className="rc-pill">{EVIDENCE_KIND[c.evidence_kind]}</span> : null}
          </li>
        ))}
      </ul>
      {open ? <div className="rc-stack-sm">{row.checks.map((c) => <Quote key={c.skill} check={c} />)}</div> : null}
      {why ? (
        <div className="rc-evidence__why">
          <strong><HelpCircle size={14} aria-hidden="true" /> Pourquoi ce résultat ?</strong>
          <ul>
            {why.map((c) => <li key={c.skill}>{evidenceLine(c)}{c.citation ? ` : « ${c.citation.quotation} »` : ''}</li>)}
          </ul>
          <p className="rc-muted">Classement : critères indispensables documentés d’abord, puis pertinence du passage. {GAP_NOTE}</p>
        </div>
      ) : null}
      <div className="rc-row rc-evidence__actions">
        <Button size="sm" variant="ghost" icon={FileText} onClick={() => openCv(row.application_id).catch((e) => showToast({ message: e.message, tone: 'error' }))}>Voir le CV</Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen((v) => !v)}>{open ? 'Masquer les preuves' : 'Voir les preuves'}</Button>
        <Button size="sm" variant="ghost" icon={HelpCircle} onClick={why ? () => setWhy(null) : explain}>Pourquoi ce résultat ?</Button>
        {decided ? null : (
          <>
            <Button size="sm" variant="secondary" icon={MessageSquare} onClick={() => show('opinion')}>Demander l’avis du responsable</Button>
            <Button size="sm" variant="primary" icon={UserCheck} onClick={() => show('shortlist')}>Présélectionner</Button>
            <Button size="sm" variant="danger" icon={XCircle} onClick={() => show('reject')}>Rejeter avec justification</Button>
          </>
        )}
      </div>
      {panel && !decided ? (
        <div className="rc-evidence__confirm">
          {panel === 'reject' ? (
            <select className="rc-select-inline" value={code} onChange={(e) => setCode(e.target.value)} aria-label="Motif de rejet">
              {REJECTION_REASON_CODES.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
            </select>
          ) : null}
          <textarea className="rc-input-inline" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            aria-label={{ shortlist: 'Justification de présélection', reject: 'Motif de rejet', opinion: 'Question au responsable' }[panel]}
            placeholder={panel === 'reject' ? 'Motif confirmé obligatoire…' : ''} />
          <div className="rc-row">
            <Button size="sm" variant="ghost" onClick={() => setPanel('')}>Annuler</Button>
            <Button size="sm" variant={panel === 'reject' ? 'danger' : 'primary'} onClick={confirm}>
              {{ shortlist: 'Confirmer la présélection', reject: 'Confirmer le rejet', opinion: 'Envoyer la demande d’avis' }[panel]}
            </Button>
          </div>
        </div>
      ) : null}
    </article>
  );
}

function Comparison({ rows, names }) {
  const [cell, setCell] = useState(null);
  const skills = [...new Set(rows.flatMap((r) => r.checks.map((c) => c.skill)))];
  return (
    <div className="rc-evidence__comparison">
      <table className="rc-table">
        <thead><tr><th>Compétence</th>{rows.map((r) => <th key={r.application_id}>{names[r.application_id] || 'Candidature'}</th>)}</tr></thead>
        <tbody>
          {skills.map((skill) => (
            <tr key={skill}>
              <th scope="row">{skill}</th>
              {rows.map((r) => {
                const c = r.checks.find((x) => x.skill === skill);
                return (
                  <td key={r.application_id}>
                    {c ? (
                      <button type="button" className="rc-evidence__cell" onClick={() => setCell({ c, who: names[r.application_id] })}>
                        {CHECK_STATUS[c.status]?.label}{c.evidence_kind ? ` · ${EVIDENCE_KIND[c.evidence_kind]}` : ''}
                      </button>
                    ) : <span className="rc-muted">Non vérifié</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {cell ? <div><strong>{cell.who}</strong><Quote check={cell.c} /></div> : <p className="rc-muted">Cliquez sur une cellule pour voir le passage cité.</p>}
    </div>
  );
}

/** "Recherche intelligente dans les CV": live evidence search over the CVs the backend authorizes for this job. */
export function CvEvidenceSearch({ recruitments, candidates, initialJobId = '' }) {
  const { showToast } = useToast();
  const jobs = useMemo(() => recruitments.filter((r) => r.backendStatus === 'approved' && [5, 6].includes(r.currentStep)), [recruitments]);
  const [jobId, setJobId] = useState('');
  const requestId = jobId || jobs.find((j) => j.id === initialJobId)?.id || jobs[0]?.id || '';
  const job = jobs.find((j) => j.id === requestId);
  const current = useRef(requestId);
  current.current = requestId;
  // Per job, once: apply the manager's requirements, analyse the CVs not analysed yet, run the search.
  const auto = useRef({});
  const [syncing, setSyncing] = useState(false);
  // Both are tagged with their request id: what is shown always belongs to the selected job.
  const [loaded, setStatus] = useState(null);
  const [failed, setStatusError] = useState(null);
  const status = loaded?.request_id === requestId ? loaded : null;
  const statusError = failed?.id === requestId ? failed.message : '';
  const [chosen, setChosen] = useState([]);
  const [question, setQuestion] = useState('');
  const [result, setResult] = useState(null);
  const [asked, setAsked] = useState('');
  const [compare, setCompare] = useState([]);
  const names = useMemo(() => Object.fromEntries(candidates.map((c) => [c.id, c.name])), [candidates]);

  useEffect(() => {
    if (!requestId) return undefined;
    let active = true;
    cvSearchStatus(requestId).then(
      (out) => { if (active) { setStatus(out); setStatusError(null); } },
      (error) => { if (active) setStatusError({ id: requestId, message: error.message }); },
    );
    return () => { active = false; };
  }, [requestId]);

  function pickJob(id) {
    if (id === requestId) return;
    setJobId(id); setChosen([]); setQuestion(''); setResult(null); setCompare([]);
  }

  const groups = status?.tools?.includes('search_cvs') ? requirementGroups(job, status.searchable_skills) : null;
  const preset = groups ? requirementsQuestion(groups) : '';

  function applyRequirements() {
    if (!groups) return;
    setChosen([...groups.must, ...groups.plus]);
    setQuestion(preset);
  }

  useEffect(() => {
    if (!status || status.request_id !== requestId || !status.tools?.includes('search_cvs')) return;
    const flags = auto.current[requestId] || (auto.current[requestId] = {});
    const list = (status.applications || []).map((a) => cvState(a).key);
    if (!flags.preset) {
      flags.preset = true;
      applyRequirements();
    }
    if (list.includes('pending') && !flags.synced) {
      flags.synced = true;
      analyse();
      return;
    }
    if (preset && list.includes('indexed') && !flags.searched) {
      flags.searched = true;
      search(preset);
    }
  }); // runs after every render; the per-job flags make each step happen once

  async function reload() {
    try { setStatus(await cvSearchStatus(requestId)); setStatusError(null); } catch (error) { setStatusError({ id: requestId, message: error.message }); }
  }

  async function analyse() {
    setSyncing(true);
    try {
      const out = await cvSearchSync(requestId);
      setStatus(out);
      const s = out.summary;
      showToast({ message: `${s.indexed} CV analysé(s), ${s.unchanged} déjà à jour, ${s.failed} en échec, ${s.no_cv} dossier(s) sans CV.`, tone: s.failed ? 'info' : 'success' });
    } catch (error) {
      showToast({ message: error.message, tone: 'error' });
    } finally {
      setSyncing(false);
    }
  }

  function toggle(skill) {
    const next = chosen.includes(skill) ? chosen.filter((s) => s !== skill) : [...chosen, skill];
    setChosen(next);
    setQuestion(questionFor(next));
  }

  async function search(q) {
    const forId = requestId;
    try {
      const out = await searchEvidence({ requestId: forId, question: q });
      if (current.current !== forId) return; // another job was chosen meanwhile
      setResult(out); setAsked(q); setCompare([]);
    } catch (error) {
      showToast({ message: error.message, tone: 'error' });
    }
  }

  async function run(e) {
    e?.preventDefault();
    const q = question.trim();
    if (!q) { showToast({ message: 'Choisissez au moins une compétence du poste.', tone: 'error' }); return; }
    await search(q);
  }

  if (!jobs.length) {
    return (
      <Card className="rc-evidence">
        <h2>Recherche intelligente dans les CV</h2>
        <p className="rc-muted">Aucun recrutement en phase de tri ou de présélection ne vous est affecté pour le moment.</p>
      </Card>
    );
  }

  const apps = status?.applications || [];
  const states = apps.map((a) => cvState(a));
  const analysed = states.filter((s) => s.key === 'indexed').length;
  const pending = states.filter((s) => s.key === 'pending').length;
  const unrecognized = (status?.allowed_skills || []).filter((s) => !(status?.searchable_skills || []).includes(s));
  const rows = result?.results || [];
  const comparedRows = rows.filter((r) => compare.includes(r.application_id));

  return (
    <Card className="rc-evidence">
      <div className="rc-row-between">
        <h2><Search size={18} aria-hidden="true" /> Recherche intelligente dans les CV</h2>
        <select className="rc-select-inline" value={requestId} onChange={(e) => pickJob(e.target.value)} aria-label="Offre d’emploi">
          {jobs.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
        </select>
      </div>

      {statusError ? (
        <div className="rc-alert rc-alert--warning" role="alert">
          <AlertCircle size={14} aria-hidden="true" /><span>{statusError}</span>
          <Button size="sm" variant="ghost" onClick={reload}>Réessayer</Button>
        </div>
      ) : !status ? <p className="rc-muted">Chargement de l’état des CV…</p> : !status.tools.includes('search_cvs') ? (
        <p className="rc-muted">La recherche n’est pas disponible pour ce recrutement à son étape actuelle, ou aucune candidature n’est à trier.</p>
      ) : (
        <>
          <div className="rc-evidence__status">
            <span>{analysed} CV analysé(s) sur {apps.length} candidature(s) à trier{pending ? ` · ${pending} à analyser` : ''}{syncing ? ' · analyse en cours…' : ''}</span>
            <Button size="sm" variant="secondary" icon={RefreshCw} onClick={analyse}>Analyser les CV</Button>
          </div>
          <ul className="rc-evidence__states">
            {apps.map((a, i) => <li key={a.application_id} className={`rc-evidence__state--${states[i].key}`}>{names[a.application_id] || 'Candidature'} — {states[i].label}</li>)}
          </ul>

          <form className="rc-stack-sm" onSubmit={run}>
            {groups ? (
              <div className="rc-row-between" style={{ flexWrap: 'wrap', gap: 'var(--space-2)' }}>
                <span className="rc-muted">
                  <Filter size={14} aria-hidden="true" /> Exigences du manager —{' '}
                  {groups.must.length ? <>indispensables : <strong>{groups.must.join(', ')}</strong></> : 'aucune indispensable vérifiable'}
                  {groups.plus.length ? <> · un plus (apprenables, souhaitables) : <strong>{groups.plus.join(', ')}</strong></> : null}
                </span>
                {question.trim() !== preset ? (
                  <Button size="sm" variant="ghost" icon={Filter} onClick={applyRequirements}>Réappliquer les exigences du manager</Button>
                ) : null}
              </div>
            ) : null}
            <div className="rc-row rc-evidence__chips" role="group" aria-label="Compétences du poste">
              {status.searchable_skills.map((s) => (
                <button type="button" key={s} className={`rc-chip ${chosen.includes(s) ? 'rc-chip--on' : ''}`} aria-pressed={chosen.includes(s)} onClick={() => toggle(s)}>{s}</button>
              ))}
            </div>
            {unrecognized.length ? (
              <p className="rc-muted">Non vérifiables automatiquement (à lire dans le CV) : {unrecognized.join(', ')}.</p>
            ) : null}
            <div className="rc-row">
              <input className="rc-input-inline" style={{ flex: 1 }} value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ex. : Qui a utilisé SQL et Python ? (SQL indispensable, Python un plus)" aria-label="Question" />
              <Button type="submit" variant="primary" icon={Search} disabled={!analysed}>Rechercher</Button>
            </div>
            {!analysed ? <p className="rc-muted">Analysez d’abord les CV de cette offre.</p> : null}
          </form>

          {result ? (
            <div className="rc-stack">
              <p className="rc-muted">
                {rows.length ? `${rows.length} candidature(s) avec au moins une preuve citée pour « ${asked} ».` : `Aucune preuve trouvée pour « ${asked} ».`}
                {' '}Les autres CV ne documentent pas ces compétences : cela ne signifie pas qu’elles sont absentes.
              </p>
              {comparedRows.length >= 2 ? <Comparison rows={comparedRows} names={names} /> : compare.length === 1 ? <p className="rc-muted">Cochez une deuxième candidature pour comparer.</p> : null}
              {rows.map((row) => (
                <ResultCard key={row.application_id} row={row} cand={candidates.find((c) => c.id === row.application_id)}
                  requestId={requestId} question={asked} compared={compare.includes(row.application_id)}
                  onCompare={() => setCompare((cur) => (cur.includes(row.application_id) ? cur.filter((x) => x !== row.application_id) : [...cur, row.application_id]))} />
              ))}
            </div>
          ) : null}
        </>
      )}
    </Card>
  );
}
