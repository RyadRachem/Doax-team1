import { useEffect, useRef, useState } from 'react';
import { X, Plus, Trash2, ArrowLeft, Save, Send, Eye, Pencil } from 'lucide-react';
import { agent } from '../../services/agentApi.js';
import { saveRequestFields, submitRequestFields } from '../../services/live/actions.js';

const REASONS = [['departure', 'Départ'], ['new_position', 'Création de poste'], ['workload', 'Surcroît d’activité'],
  ['new_initiative', 'Nouveau projet']];
const REASON = Object.fromEntries(REASONS);
// Stored value, identical to the assistant's labels (agentic backend_http REASON_LABELS), so a resubmission
// does not look like a change of reason.
const STORED_REASON = { departure: 'Départ', new_position: 'Création de poste', workload: "Surcroît d'activité", new_initiative: 'Nouveau projet' };
const CATEGORIES = [['must_have', 'Indispensable à l’arrivée'], ['learnable', 'Acquérable après l’embauche'],
  ['nice_to_have', 'Optionnelle (un plus)']];
const TO_BACKEND = { must_have: 'must', learnable: 'learnable', nice_to_have: 'nice' };
const FROM_BACKEND = { must: 'must_have', learnable: 'learnable', nice: 'nice_to_have' };
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const MANY_PLACES = /[,;/+]|\b(?:and|et|or|ou)\b/i;
const segment = encodeURIComponent;
const splitList = (text) => text.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);
const text = (x) => (x || '').trim() || null;
const frenchDay = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('fr-FR',
  { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
const plain = (s) => String(s || '').toLowerCase().replace(/[’']/g, "'").trim();
/** A reason stored as a French label (sent by the assistant) or as a code: back to the select's code. */
const reasonKey = (value) => (REASON[value] ? value : (REASONS.find(([, l]) => plain(l) === plain(value))?.[0] || value || ''));

/* ------------------------------ adapters --------------------------------- */

/** Assistant draft → form values (one work location: the assistant's draft has a single one). */
function fromAgentDraft(d = {}) {
  const startIso = ISO_DAY.test(d.start_date || '') ? d.start_date : '';
  return {
    values: {
      job_title: d.job_title || '', department: d.department || '',
      positions: [{ location: d.location || '', count: d.headcount ? String(d.headcount) : '' }],
      start_date: startIso, reason: reasonKey(d.reason), justification: d.justification || '',
      responsibilities: (d.responsibilities || []).join('\n'),
      skills: (d.skills || []).map((s) => ({ name: s.name || '', category: s.category || '' })),
      experience: d.experience || '', languages: (d.languages || []).join(', '), tools: (d.tools || []).join(', '),
      additional_info: d.additional_info || (d.team_context ? `Équipe : ${d.team_context}` : ''),
    },
    // Kept as they are: urgency, team context, mentoring, and a start date said in words ("février 2027").
    rest: { urgency: d.urgency ?? null, team_context: d.team_context ?? null,
      mentoring_available: d.mentoring_available ?? null, startText: startIso ? '' : (d.start_date || '') },
  };
}

function toAgentDraft(v, rest) {
  const count = Number.parseInt(v.positions[0]?.count, 10);
  return {
    job_title: text(v.job_title), department: text(v.department), headcount: count >= 1 ? count : null,
    location: text(v.positions[0]?.location), start_date: v.start_date || rest.startText || null,
    reason: REASON[v.reason] ? v.reason : null, justification: text(v.justification),
    responsibilities: v.responsibilities.split('\n').map((x) => x.trim()).filter(Boolean),
    skills: v.skills.filter((s) => s.name.trim()).map((s) => ({ name: s.name.trim(), category: s.category || null })),
    experience: text(v.experience), languages: splitList(v.languages), tools: splitList(v.tools),
    additional_info: text(v.additional_info),
    urgency: rest.urgency, team_context: rest.team_context, mentoring_available: rest.mentoring_available,
  };
}

/** Backend request (live store record) → form values; several work locations are kept. */
function fromRecord(rec) {
  const positions = (rec.positions || []).map((p) => ({ location: p.location || '', count: p.count ? String(p.count) : '' }));
  return {
    values: {
      job_title: rec.title === '(sans titre)' ? '' : rec.title || '', department: rec.department || '',
      positions: positions.length ? positions : [{ location: '', count: '' }],
      start_date: ISO_DAY.test(rec.startDate || '') ? rec.startDate : '', reason: reasonKey(rec.reasonType),
      justification: rec.reasonDetail || '', responsibilities: rec.justification || '',
      skills: (rec.skills || []).map((s) => ({ name: s.name || '', category: FROM_BACKEND[s.category] || s.tierCategory || '' })),
      experience: rec.experience || '', languages: (rec.languages || []).join(', '), tools: (rec.tools || []).join(', '),
      additional_info: rec.additionalInfo || '',
    },
    rest: { startText: '' },
  };
}

/** Form values → backend PATCH body (only the fields the form shows). */
function toBackendBody(v) {
  return {
    title: text(v.job_title), department: text(v.department), reason: STORED_REASON[v.reason] || text(v.reason),
    reason_details: text(v.justification), start_date: ISO_DAY.test(v.start_date) ? v.start_date : null,
    responsibilities: v.responsibilities.split('\n').map((x) => x.trim()).filter(Boolean).join('\n') || null,
    positions: v.positions.filter((p) => p.location.trim() || p.count)
      .map((p) => ({ location: text(p.location), count: Number.parseInt(p.count, 10) >= 1 ? Number.parseInt(p.count, 10) : null })),
    skills: v.skills.filter((s) => s.name.trim() && s.category).map((s) => ({ name: s.name.trim(), category: TO_BACKEND[s.category] })),
    experience: text(v.experience), languages: splitList(v.languages), tools: splitList(v.tools),
    additional_info: text(v.additional_info),
  };
}

/** Only what the backend refuses to receive empty on submission (nothing optional blocks sending). */
function missingFields(v, rest, singlePosition) {
  const out = [];
  if (!v.job_title.trim()) out.push('l’intitulé du poste');
  if (!v.reason) out.push('le motif du recrutement');
  const rows = v.positions.filter((p) => p.location.trim() || p.count);
  if (!rows.length || rows.some((p) => !(Number.parseInt(p.count, 10) >= 1))) out.push('le nombre de postes');
  if (!rows.length || rows.some((p) => !p.location.trim())) out.push('le lieu de travail');
  else if (singlePosition && MANY_PLACES.test(rows[0].location)) out.push('un seul lieu de travail (une ville)');
  if (!ISO_DAY.test(v.start_date || '')) out.push('la date de début exacte');
  if (!v.responsibilities.trim()) out.push('au moins une mission');
  const skills = v.skills.filter((s) => s.name.trim());
  if (!skills.some((s) => s.category === 'must_have')) out.push('au moins une compétence indispensable');
  if (skills.some((s) => !s.category)) out.push('la catégorie de chaque compétence');
  return out;
}

/** Exactly what the DRH will read on the request, section by section. */
function RequestPreview({ v }) {
  const skills = v.skills.filter((s) => s.name.trim());
  const by = (c) => skills.filter((s) => s.category === c).map((s) => s.name.trim());
  const places = v.positions.filter((p) => p.location.trim() || p.count)
    .map((p) => `${p.count || '?'} poste${Number(p.count) > 1 ? 's' : ''} à ${p.location || 'lieu à préciser'}`).join(' · ');
  const rows = [
    ['Département', v.department.trim()], ['Postes', places],
    ['Prise de poste', ISO_DAY.test(v.start_date) ? frenchDay(v.start_date) : ''],
    ['Motif', REASON[v.reason] || v.reason], ['Justification', v.justification.trim()],
    ['Expérience requise', v.experience.trim()], ['Langues', splitList(v.languages).join(', ')],
    ['Outils et technologies', splitList(v.tools).join(', ')],
  ].filter(([, value]) => value);
  const missions = v.responsibilities.split('\n').map((x) => x.trim()).filter(Boolean);
  return <div className="ag-form__preview">
    <h3>{v.job_title.trim() || 'Intitulé du poste à préciser'}</h3>
    <dl>{rows.map(([k, value]) => <div key={k}><dt>{k}</dt><dd>{value}</dd></div>)}</dl>
    {missions.length ? <section><h4>Missions</h4><ul>{missions.map((m) => <li key={m}>{m}</li>)}</ul></section> : null}
    {CATEGORIES.map(([key, label]) => (by(key).length ? <section key={key}><h4>{label}</h4><p>{by(key).join(' · ')}</p></section> : null))}
    {v.additional_info.trim() ? <section><h4>Informations complémentaires</h4><p>{v.additional_info.trim()}</p></section> : null}
  </div>;
}

/* ------------------------------- editor ---------------------------------- */

/**
 * The structured request: sections, add/remove skills and locations, preview of what the DRH receives,
 * save as draft, explicit send. Closing never loses edits (onBack saves them first).
 */
function RequestEditor({ initial, singlePosition, heading, intro, backLabel, sendLabel, onBack, onSaveDraft, onSubmit, savedNote, allowIncomplete = false }) {
  // Rendered once the request is loaded: `initial` is always set.
  const [base, setBase] = useState(initial);
  const [values, setValues] = useState(initial.values);
  const [tab, setTab] = useState('edit');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(savedNote || '');
  const panel = useRef(null);

  useEffect(() => { panel.current?.focus(); }, []);

  const missing = values ? missingFields(values, base?.rest, singlePosition) : [];
  const dirty = Boolean(values && base && JSON.stringify(values) !== JSON.stringify(base.values));
  const reasonOptions = values?.reason && !REASON[values.reason] ? [...REASONS, [values.reason, values.reason]] : REASONS;

  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const set = (key) => (e) => setValues((prev) => ({ ...prev, [key]: e.target.value }));
  const setRow = (list, i, key, value) => setValues((prev) => ({ ...prev, [list]: prev[list].map((x, j) => (j === i ? { ...x, [key]: value } : x)) }));
  const addRow = (list, row) => setValues((prev) => ({ ...prev, [list]: [...prev[list], row] }));
  const removeRow = (list, i) => setValues((prev) => ({ ...prev, [list]: prev[list].filter((_, j) => j !== i) }));

  async function run(label, work) {
    if (busy) return;
    setBusy(label); setError('');
    try { await work(); } catch (e) { setError(e.message || 'Service indisponible.'); } finally { setBusy(''); }
  }
  const back = () => run('back', () => onBack(values, dirty));
  const saveDraft = () => run('draft', async () => {
    const next = await onSaveDraft(values);
    if (next) { setBase(next); setValues(next.values); } else setBase((b) => ({ ...b, values }));
    setSaved('Brouillon enregistré dans « Mes demandes ». Il n’est pas encore envoyé à la DRH.');
  });
  const send = () => run('send', () => onSubmit(values));

  return <div className="ag-mgr__overlay">
    <div className="ag-form" role="dialog" aria-modal="true" aria-labelledby="ag-form-title" tabIndex={-1} ref={panel}
      onKeyDown={(e) => { if (e.key === 'Escape' && !busy) back(); }}>
      <header>
        <div><h2 id="ag-form-title">{heading}</h2><p>{intro} Les champs marqués * sont exigés pour l’envoi.</p></div>
        <button type="button" aria-label={backLabel} disabled={Boolean(busy)} onClick={back}><X size={18} /></button>
      </header>
      <div className="ag-form__tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === 'edit'} onClick={() => setTab('edit')}><Pencil size={14} /> Modifier</button>
        <button type="button" role="tab" aria-selected={tab === 'preview'} onClick={() => setTab('preview')} disabled={!values}>
          <Eye size={14} /> Aperçu DRH</button>
      </div>
      <div className="ag-form__body">
        {!values && !error ? <p role="status">Chargement de la demande…</p> : null}
        {values && tab === 'edit' ? <>
          <fieldset><legend>Le poste</legend>
            <label className="ag-form__wide">Intitulé du poste *<input value={values.job_title} onChange={set('job_title')} maxLength={200} /></label>
            <label>Département<input value={values.department} onChange={set('department')} maxLength={200} /></label>
            <label>Date de début *<input type="date" value={values.start_date} onChange={set('start_date')} />
              {base?.rest?.startText && !values.start_date ? <small>Indiqué dans la conversation : « {base.rest.startText} »</small> : null}</label>
            <div className="ag-form__wide ag-form__skills">
              {values.positions.map((p, i) => <div key={i} className="ag-form__skill">
                <label>{singlePosition ? 'Lieu de travail (une ville) *' : `Lieu ${i + 1} *`}
                  <input value={p.location} maxLength={200} onChange={(e) => setRow('positions', i, 'location', e.target.value)} /></label>
                <label>Nombre de postes *<input type="number" min={1} max={10000} value={p.count}
                  onChange={(e) => setRow('positions', i, 'count', e.target.value)} /></label>
                {!singlePosition && values.positions.length > 1 ? <button type="button" className="ag-form__icon"
                  aria-label={`Retirer le lieu ${i + 1}`} onClick={() => removeRow('positions', i)}><Trash2 size={16} /></button> : <span />}
              </div>)}
              {!singlePosition ? <button type="button" className="ag-mgr__btn" onClick={() => addRow('positions', { location: '', count: '' })}>
                <Plus size={14} /> Ajouter un lieu</button> : null}
            </div>
          </fieldset>
          <fieldset><legend>Pourquoi ce recrutement</legend>
            <label>Motif *<select value={values.reason} onChange={set('reason')}>
              <option value="">Choisir…</option>{reasonOptions.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label className="ag-form__wide">Justification<textarea rows={2} value={values.justification} onChange={set('justification')} maxLength={5000} /></label>
          </fieldset>
          <fieldset><legend>Missions *</legend>
            <label className="ag-form__wide">Une mission par ligne<textarea rows={4} value={values.responsibilities} onChange={set('responsibilities')} /></label>
          </fieldset>
          <fieldset><legend>Compétences</legend>
            <div className="ag-form__wide ag-form__skills">
              {values.skills.length === 0 ? <p className="ag-form__hint">Aucune compétence pour l’instant : ajoutez-en au moins une indispensable.</p> : null}
              {values.skills.map((s, i) => <div key={i} className="ag-form__skill">
                <input aria-label={`Compétence ${i + 1}`} value={s.name} maxLength={120} placeholder="Ex. SQL"
                  onChange={(e) => setRow('skills', i, 'name', e.target.value)} />
                <select aria-label={`Catégorie de la compétence ${i + 1}`} value={s.category} onChange={(e) => setRow('skills', i, 'category', e.target.value)}>
                  <option value="">Catégorie à choisir…</option>{CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                <button type="button" className="ag-form__icon" aria-label={`Retirer ${s.name || 'cette compétence'}`} onClick={() => removeRow('skills', i)}><Trash2 size={16} /></button>
              </div>)}
              <button type="button" className="ag-mgr__btn" onClick={() => addRow('skills', { name: '', category: 'must_have' })}><Plus size={14} /> Ajouter une compétence</button>
            </div>
          </fieldset>
          <fieldset><legend>Profil recherché</legend>
            <label className="ag-form__wide">Expérience requise<input value={values.experience} onChange={set('experience')} maxLength={2000} placeholder="Ex. 2 à 3 ans en analyse de données" /></label>
            <label>Langues (séparées par des virgules)<input value={values.languages} onChange={set('languages')} placeholder="français, anglais" /></label>
            <label>Outils et technologies<input value={values.tools} onChange={set('tools')} placeholder="Power BI, Git" /></label>
          </fieldset>
          <fieldset><legend>Informations complémentaires</legend>
            <label className="ag-form__wide">Contexte, équipe, conditions…<textarea rows={3} value={values.additional_info} onChange={set('additional_info')} maxLength={5000} /></label>
          </fieldset>
        </> : null}
        {values && tab === 'preview' ? <RequestPreview v={values} /> : null}
        {values && missing.length ? <p className="ag-form__missing" role="status">
          {allowIncomplete
            ? <>Il manque encore : {missing.join(', ')}. Vous pouvez quand même envoyer : ces points seront marqués « À préciser avec la DRH » sur la demande.</>
            : <>Pour envoyer à la DRH, il manque : {missing.join(', ')}. Vous pouvez enregistrer un brouillon dès maintenant.</>}</p> : null}
        {saved ? <p className="ag-mgr__note">{saved}</p> : null}
        {error ? <p role="alert" className="ag-warning">{error}</p> : null}
      </div>
      <footer>
        <button type="button" className="ag-mgr__btn" disabled={Boolean(busy)} onClick={back}>
          <ArrowLeft size={15} /> {busy === 'back' ? 'Enregistrement…' : backLabel}</button>
        <span className="ag-form__spacer" />
        <button type="button" className="ag-mgr__btn" disabled={Boolean(busy) || !values} onClick={saveDraft}>
          <Save size={15} /> {busy === 'draft' ? 'Enregistrement…' : 'Enregistrer comme brouillon'}</button>
        {tab === 'edit'
          ? <button type="button" className="ag-mgr__btn ag-mgr__btn--primary" disabled={Boolean(busy) || !values || (missing.length > 0 && !allowIncomplete)}
            onClick={() => setTab('preview')}><Eye size={15} /> Vérifier l’aperçu et envoyer</button>
          : <button type="button" className="ag-mgr__btn ag-mgr__btn--primary" disabled={Boolean(busy) || (missing.length > 0 && !allowIncomplete)} onClick={send}>
            <Send size={15} /> {busy === 'send' ? 'Envoi…' : sendLabel}</button>}
      </footer>
    </div>
  </div>;
}

/* ------------------------------ variants --------------------------------- */

/** From the assistant: every edit is kept on the conversation; the agent creates and submits the request. */
export function ManagerRequestForm({ conversationId, onClose, onSubmitted, onDraftSaved }) {
  const base = `/manager/request-assistant/conversations/${segment(conversationId)}`;
  const [initial, setInitial] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [savedNote, setSavedNote] = useState(null);

  useEffect(() => {
    const abort = new AbortController();
    agent(`${base}/draft`, undefined, { signal: abort.signal })
      .then((review) => { setInitial(fromAgentDraft(review.draft)); setSavedNote(review.backend_request_id ? 'Un brouillon de cette demande est déjà enregistré dans « Mes demandes ».' : ''); })
      .catch((e) => { if (!abort.signal.aborted) setLoadError(e.message); });
    return () => abort.abort();
  }, [base]);

  const persist = async (values) => {
    const review = await agent(`${base}/draft`, { draft: toAgentDraft(values, initial.rest) }, { method: 'PUT' });
    return fromAgentDraft(review.draft);
  };

  if (loadError) {
    return <div className="ag-mgr__overlay"><div className="ag-form" role="alertdialog" aria-label="Erreur">
      <div className="ag-form__body"><p role="alert" className="ag-warning">Impossible d’ouvrir la demande : {loadError}</p></div>
      <footer><button type="button" className="ag-mgr__btn" onClick={onClose}>Revenir à la conversation</button></footer></div></div>;
  }
  if (savedNote === null) return <div className="ag-mgr__overlay"><div className="ag-form"><div className="ag-form__body"><p role="status">Chargement de la demande…</p></div></div></div>;
  return <RequestEditor initial={initial} singlePosition allowIncomplete savedNote={savedNote}
    heading="Revoir ma demande avant l’envoi à la DRH"
    intro="Corrigez ce que l’assistant a compris et complétez le reste."
    backLabel="Continuer à préciser avec l’assistant" sendLabel="Confirmer et envoyer à la DRH"
    onBack={async (values, dirty) => { if (dirty) await persist(values); onClose(); }}
    onSaveDraft={async (values) => {
      const out = await agent(`${base}/save-draft`, { draft: toAgentDraft(values, initial.rest) });
      const next = await persist(values);
      onDraftSaved?.(out);
      return next;
    }}
    onSubmit={async (values) => {
      const result = await agent(`${base}/submit`, { confirm: true, draft: toAgentDraft(values, initial.rest) });
      onSubmitted(result);
    }} />;
}

/** From "Mes demandes": complete a saved draft, or correct a request the DRH returned, and send it (same request). */
export function RequestEditForm({ rec, onClose, onSubmitted }) {
  const [initial] = useState(() => fromRecord(rec));
  const returned = rec.backendStatus === 'returned';
  return <RequestEditor initial={initial} singlePosition={false}
    heading={returned ? 'Corriger la demande retournée par la DRH' : 'Compléter et envoyer ma demande'}
    intro={returned ? `Modifications demandées : ${rec.returnReason || 'voir les échanges avec la DRH'}.` : 'Ce brouillon n’est pas encore envoyé à la DRH.'}
    backLabel="Fermer sans envoyer" sendLabel={returned ? 'Renvoyer à la DRH' : 'Confirmer et envoyer à la DRH'}
    onBack={async (values, dirty) => {
      if (dirty) await saveRequestFields({ id: rec.id, body: toBackendBody(values) });
      onClose();
    }}
    onSaveDraft={async (values) => { await saveRequestFields({ id: rec.id, body: toBackendBody(values) }); return null; }}
    onSubmit={async (values) => {
      await submitRequestFields({ id: rec.id, body: toBackendBody(values) });
      onSubmitted?.();
    }} />;
}
