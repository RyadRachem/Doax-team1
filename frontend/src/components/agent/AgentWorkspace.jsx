import { useEffect, useRef, useState } from 'react';
import { X, Send, Plus, ArrowUp, Save } from 'lucide-react';
import { Link } from 'react-router-dom';
import { agent } from '../../services/agentApi.js';
import { displayRef } from '../../utils/displayRef.js';
import { ManagerRequestForm } from './ManagerRequestForm.jsx';
import './agent.css';

const statuses = {
  executed:'Action exécutée', cancelled:'Annulée', failed:'Échec', stale:'Proposition à actualiser',
  expired:'Expirée', superseded:'Remplacée', executing:'Traitement en cours',
};
const progressLabels = {planning:'Planification…', processing:'Analyse…', proposal:'Proposition reçue…'};
const segment = encodeURIComponent;

function Evidence({ rows = [] }) {
  return rows.map(row => <article key={row.application_id}>
    <strong>{row.application_id}</strong>
    {row.checks?.map((c,i) => <div key={i}>
      <b>{c.skill}</b> · {c.status}
      {c.citation && <blockquote>{c.citation.quotation}
        <small>{c.citation.document_id} · page {c.citation.page}</small></blockquote>}
    </div>)}
  </article>);
}

function Proposal({ card, decide, busy, inspect }) {
  const [elapsed,setElapsed] = useState(false);
  useEffect(()=>{
    if (!card.expires_at) return;
    const timer = setTimeout(()=>setElapsed(true),Math.max(0,Date.parse(card.expires_at)-Date.now()));
    return ()=>clearTimeout(timer);
  },[card.expires_at]);
  const expired = elapsed && card.status==='awaiting_confirmation';
  const pending = card.type === 'pending_action' && card.status === 'awaiting_confirmation' && !expired;
  const run = /^\/orchestrations\/([a-zA-Z0-9_-]+)$/.exec(card.details_url || '')?.[1];
  return <article>
    <strong>{card.title}</strong>
    <small>{expired ? 'Expirée' : statuses[card.status] || (card.preview_only ? 'Aperçu uniquement' : 'À vérifier')}</small>
    <p>{card.summary || card.message}</p>
    {card.rows?.map((r,i) => <section key={i}>
      <b>{r.label}</b>
      <div>{r.before}{r.before && r.after && ' → '}{r.after}</div>
      <p>{r.note}</p>
    </section>)}
    {[...card.effects || [], ...card.details || [], ...card.trace || []].map((t,i) => <p key={i}>{t}</p>)}
    {card.warnings?.map((w,i) => <p className="ag-warning" key={i}>{w}</p>)}
    {run && <button disabled={busy} onClick={()=>inspect(run)}>Étapes et questions</button>}
    {pending && <div className="ag-actions">
      {card.cancel_url && <button disabled={busy} onClick={()=>decide(card,'cancel')}>Annuler</button>}
      {!card.preview_only && card.confirm_url &&
        <button className="ag-primary" disabled={busy} onClick={()=>decide(card,'confirm')}>Confirmer</button>}
    </div>}
  </article>;
}

export function AgentWorkspace({role,onClose}) {
  const manager = role === 'responsable';
  const base = manager ? '/manager/request-assistant/conversations' : '/assistant/conversations';
  const [mode,setMode] = useState('chat');
  const [history,setHistory] = useState([]);
  const [id,setId] = useState('');
  const [messages,setMessages] = useState([]);
  const [cards,setCards] = useState([]);
  const [state,setState] = useState(null);
  const [rows,setRows] = useState([]);
  const [kits,setKits] = useState([]);
  const [text,setText] = useState('');
  const [request,setRequest] = useState('');
  const [error,setError] = useState('');
  const [stage,setStage] = useState('');
  const [health,setHealth] = useState(null);
  const active = useRef(null);
  const log = useRef(null);
  const busy = Boolean(stage);

  useEffect(()=>{
    const init = new AbortController();
    const read = path=>agent(path,undefined,{signal:init.signal});
    read('/health').then(setHealth).catch(()=>{});
    read(base).then(setHistory)
      .catch(e=>{if (!init.signal.aborted) setError(e.message);});
    return ()=>{init.abort();active.current?.abort();};
  },[base]);

  useEffect(()=>{
    if(log.current) log.current.scrollTop = log.current.scrollHeight;
  },[messages,cards,kits,error]);

  async function perform(work) {
    if (active.current) return;
    const task = new AbortController();
    active.current = task;
    setStage('Traitement…');
    setError('');
    try {
      await work((path,body,stream=false)=>agent(path,body,{signal:task.signal,
        progress:stream ? value=>setStage(progressLabels[value] || 'Traitement…'):undefined}));
    } catch(e) {
      if (!task.signal.aborted) setError(e.message || 'Service indisponible.');
    } finally {
      active.current = null;
      setStage('');
    }
  }

  function reset(next) {
    setMode(next); setMessages([]); setCards([]); setState(null); setKits([]);
    setId(''); setText(''); setError(''); setRows([]); setRequest('');
  }

  function reopen(key) {
    if (!key) return reset('chat');
    perform(async call=>{
      const saved = await call(base+'/'+segment(key));
      reset('chat');
      setId(key); setMessages(saved.messages); setState(saved.state);
      setCards(saved.open_cards || []);
    });
  }

  function send(event) {
    event.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    perform(async call=>{
      if (mode === 'search') {
        setRows([]);
        const data = await call('/agent/evidence',{request_id:request.trim(),question:message,tool:'search_cvs'});
        setRows(data.results);
        setMessages([{content:data.no_evidence ? 'Aucune preuve trouvée.' : 'Résultats avec sources'}]);
        return;
      }
      if (mode === 'plan') {
        const plan = await call('/orchestrations/stream',{recruitment:message},true);
        setMessages([{content:[plan.message,...plan.options || []].join('\n')}]);
        setCards(plan.card ? [plan.card] : []); setKits([]); setText('');
        return;
      }
      const path = id ? base+'/'+segment(id)+'/messages' : base;
      const stream = Boolean(id && !manager);
      const turn = await call(path+(stream?'/stream':''),{message},stream);
      const key = turn.conversation_id;
      setText(''); setId(key);
      setHistory(prev=>[{id:key,title:prev.find(h=>h.id===key)?.title || message.slice(0,60)},...prev.filter(h=>h.id!==key)]);
      setMessages(prev=>[...prev,{role:'user',content:message},
        {content:turn.assistant_message,steps:turn.steps,evidence:turn.evidence}]);
      if (manager) setState(turn);
      else setCards(prev=>[...prev.filter(c=>!turn.cards.some(n=>n.action_type===c.action_type)),...turn.cards]);
    });
  }

  function decide(card,verb) {
    perform(async call=>{
      const result = await call('/actions/'+segment(card.action_id)+'/'+verb,{});
      setCards(prev=>prev.map(c=>c.action_id===card.action_id ?
        {...result.card,status:result.status,details_url:result.card.details_url || card.details_url}:c));
      setMessages(prev=>[...prev,{content:result.message}]);
      if (result.status==='executed') window.dispatchEvent(new CustomEvent('doxa:action-executed'));
    });
  }

  function inspect(run) {
    perform(async call=>{
      const path = '/orchestrations/'+segment(run);
      const data = await call(path);
      setMessages(prev=>[...prev,{content:data.error || data.status,steps:data.steps}]);
      setKits(data.kits_ready ? await call(path+'/kits') : []);
    });
  }

  if (manager) return <ManagerChat {...{id,mode,messages,state,setState,busy,stage,error,text,setText,reopen,reset,send,log}}/>;

  return <div className="ag-space">
    <header><strong>{manager?'Demande de recrutement':'Assistant Recrulia'}</strong>
      {onClose && <button aria-label="Fermer" onClick={onClose}><X size={17}/></button>}</header>
    <small>{health ? (health.backend_mode==='mock'?'Agent · données de démonstration':'Agent · mode HTTP'):'Agent · connexion à vérifier'}
      {health && !health.llm_configured && ' · Modèle IA non configuré'}</small>
    <div className="ag-actions">
      <select disabled={busy} aria-label="Conversation" value={mode==='chat'?id:''} onChange={e=>reopen(e.target.value)}>
        <option value="">Conversations</option>
        {history.map(h=><option key={h.id} value={h.id}>{h.title}</option>)}
      </select>
      <button disabled={busy} onClick={()=>reset('chat')}><Plus size={14}/> Nouvelle</button>
      {health?.evidence_enabled && role==='recruteur' && <button disabled={busy} onClick={()=>reset('search')}>Recherche CV</button>}
      {['evaluateur_interne','recruteur'].includes(role) && health?.backend_mode==='mock' &&
        <button disabled={busy} onClick={()=>reset('plan')}>Planifier</button>}
      {role==='evaluateur_operationnel' && health?.backend_mode==='mock' && <button disabled={busy} onClick={()=>perform(async call=>{
        const data=await call('/assessor/interview-kits'); reset('kits'); setKits(data);
      })}>Mes questions</button>}
    </div>
    <div className="ag-log" ref={log} aria-live="polite">
      {mode==='chat' && !messages.length && <p>Décrivez votre besoin. Vérifiez les propositions avant de les confirmer.</p>}
      {mode==='plan' && !messages.length && <p>Indiquez le poste pour préparer le planning des candidats présélectionnés. Vous pourrez le vérifier avant de confirmer.</p>}
      {mode==='kits' && !kits.length && <p>Aucun kit disponible.</p>}
      {messages.map((m,i)=><div key={i} className={['manager','user'].includes(m.role)?'ag-user':'ag-bot'}>
        {m.content}
        {m.steps?.map((s,j)=><small key={j}>{s.title || s.tool} · {s.status} · {s.summary}</small>)}
        <Evidence rows={m.evidence}/></div>)}
      {mode==='search' && <Evidence rows={rows}/>}
      {cards.map(c=><Proposal key={c.action_id} card={c} busy={busy} decide={decide} inspect={inspect}/>)}
      {kits.map(k=><article key={k.interview_id || k.application_id}><strong>{k.candidate_label} · {k.slot}</strong>
        <p>{k.summary}</p>{k.questions.map((q,i)=><section key={i}><b>{q.criterion}</b>
          <p>{q.question}</p><small>{q.look_for}</small></section>)}</article>)}
      {busy && <p role="status">{stage}</p>}
      {error && <p role="alert" className="ag-warning">{error}</p>}
      {error && mode==='chat' && id && <button disabled={busy} onClick={()=>reopen(id)}>Recharger la conversation</button>}
    </div>
    {mode!=='kits' && state?.status!=='submitted' && <form onSubmit={send}>
      {mode==='search' && <input required placeholder="Référence de la demande" aria-label="Référence de la demande"
        value={request} disabled={busy} onChange={e=>setRequest(e.target.value)}/>}
      <textarea aria-label="Votre message" placeholder={mode==='plan'?'Poste ou référence à planifier':mode==='search'?'Compétences recherchées':'Votre message…'}
        value={text} disabled={busy} maxLength={mode==='plan'?200:mode==='search'?500:2000}
        onChange={e=>setText(e.target.value)} onKeyDown={e=>{
          if(e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form.requestSubmit();}
        }}/>
      <button className="ag-primary" disabled={busy || !text.trim()} aria-label="Envoyer"><Send size={17}/></button>
    </form>}
  </div>;
}

/** Manager request assistant: centered conversation; the three actions stay visible once the request has started. */
function ManagerChat({id,mode,messages,state,setState,busy,stage,error,text,setText,reopen,reset,send,log}) {
  const [review,setReview] = useState(false);
  const [saving,setSaving] = useState(false);
  const [saved,setSaved] = useState(null);
  const [actionError,setActionError] = useState('');
  const input = useRef(null);
  const submitted = state?.status === 'submitted';
  // While a turn is running, `text` still holds the message being sent: show it right away.
  const pending = busy && mode === 'chat' ? text.trim() : '';
  const empty = !messages.length && !state && !pending;
  // After the first meaningful message the manager can always stop, keep going or save: never trapped.
  const showActions = Boolean(id) && !submitted && messages.length > 0;

  function keepTalking() {
    setReview(false);
    setTimeout(()=>input.current?.focus(),0);
  }

  async function saveDraft() {
    if (saving) return;
    setSaving(true); setActionError('');
    try {
      const out = await agent('/manager/request-assistant/conversations/'+segment(id)+'/save-draft',{});
      setSaved(out);
      window.dispatchEvent(new CustomEvent('doxa:action-executed'));  // refresh "Mes demandes"
    } catch(e) { setActionError(e.message || 'Enregistrement impossible.'); }
    finally { setSaving(false); }
  }

  function submitted_(result) {
    setReview(false);
    setState(prev=>({...prev,status:'submitted',submitted_request_id:result.request_id}));
    window.dispatchEvent(new CustomEvent('doxa:action-executed'));  // refresh "Mes demandes" and the DRH lists
  }

  return <div className="ag-mgr">
    <div className={`ag-mgr__log${empty ? ' ag-mgr__log--empty' : ''}`} ref={log} aria-live="polite">
      {empty && <div className="ag-mgr__empty">
        <h1>Créer une nouvelle demande ?</h1>
        <p>Décrivez le poste à pourvoir. L’assistant prépare la demande ; vous pouvez arrêter les questions à tout moment,
          corriger la demande dans un formulaire et l’envoyer à la DRH.</p>
      </div>}
      {messages.map((m,i)=><div key={i} className={['manager','user'].includes(m.role)?'ag-mgr__msg ag-mgr__msg--user':'ag-mgr__msg'}>
        {m.content}
      </div>)}
      {pending && <div className="ag-mgr__msg ag-mgr__msg--user">{pending}</div>}
      {busy && <div className="ag-mgr__typing" role="status" aria-label={stage}><span/><span/><span/></div>}
      {submitted && !busy && <div className="ag-mgr__done">
        <span>Demande envoyée à la DRH{state?.submitted_request_id ? <> · référence <strong title={state.submitted_request_id}>{displayRef(state.submitted_request_id)}</strong></> : null}.
          {' '}<Link to="/mes-demandes">Voir dans « Mes demandes »</Link></span>
        <button type="button" className="ag-mgr__btn" onClick={()=>{ setSaved(null); reset('chat'); }}>Nouvelle demande</button>
      </div>}
      {error && <p role="alert" className="ag-warning">{error}</p>}
      {error && id && <button className="ag-mgr__btn" disabled={busy} onClick={()=>reopen(id)}>Recharger la conversation</button>}
    </div>
    {showActions && <div className="ag-mgr__actions ag-mgr__actions--bar">
      <button type="button" className="ag-mgr__btn ag-mgr__btn--primary" disabled={busy} onClick={()=>setReview(true)}>
        <Send size={15}/> J’ai terminé — Revoir ma demande</button>
      <button type="button" className="ag-mgr__btn" onClick={keepTalking}>Continuer à préciser</button>
      <button type="button" className="ag-mgr__btn" disabled={busy || saving} onClick={saveDraft}>
        <Save size={15}/> {saving ? 'Enregistrement…' : 'Enregistrer comme brouillon'}</button>
      {saved && <span className="ag-mgr__saved">Brouillon enregistré · <Link to="/mes-demandes">Mes demandes</Link></span>}
      {actionError && <span role="alert" className="ag-warning">{actionError}</span>}
    </div>}
    <form className="ag-mgr__composer" onSubmit={send}>
      <textarea ref={input} rows={1} aria-label="Votre message"
        placeholder={submitted ? 'Demande envoyée à la DRH' : 'Décrivez votre besoin…'}
        value={pending ? '' : text} disabled={busy || submitted} maxLength={2000}
        onChange={e=>setText(e.target.value)} onKeyDown={e=>{
          if(e.key==='Enter' && !e.shiftKey && !e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form.requestSubmit();}
        }}/>
      <button className="ag-mgr__send" disabled={busy || submitted || !text.trim()} aria-label="Envoyer"><ArrowUp size={18}/></button>
    </form>

    {review && id && <ManagerRequestForm conversationId={id} onClose={keepTalking} onSubmitted={submitted_}
      onDraftSaved={out=>{ setSaved(out); window.dispatchEvent(new CustomEvent('doxa:action-executed')); }}/>}
  </div>;
}
