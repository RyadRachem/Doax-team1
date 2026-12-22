// One browser session, in memory only. Never use a demo identity for a live request.
const env = import.meta.env || {}; // undefined outside Vite (node tests)
export const demo = env.VITE_DEMO !== 'false';
const authRoot = (env.VITE_BACKEND_URL || '/doxa-backend').replace(/\/$/, '');
const agentRoot = (env.VITE_AGENT_URL || '/doxa-agent').replace(/\/$/, '');
const roles = {manager:'responsable', hr:'drh', recruiter:'recruteur',
  internal_evaluator:'evaluateur_interne', assessor:'evaluateur_operationnel'};
let session;
let refreshing;

async function failure(response) {
  const data = await response.json().catch(() => ({}));
  const fallback = {
    401:'Session expirée. Reconnectez-vous.', 403:'Accès refusé pour ce rôle.',
    404:'Ressource introuvable ou fonctionnalité indisponible.',
    409:'Données modifiées. Rechargez la proposition.',
    422:'Vérifiez les champs du formulaire.', 429:'Trop de demandes. Réessayez dans une minute.',
    502:'Service métier indisponible.', 503:'Service indisponible.',
  };
  const message = data?.error?.message || data?.message || fallback[response.status];
  throw new Error(typeof message === 'string' ? message : 'Erreur HTTP ' + response.status);
}

async function auth(path, body, token) {
  const response = await fetch(authRoot + '/auth/' + path, {
    method:body ? 'POST' : 'GET', redirect:'error', cache:'no-store', signal:AbortSignal.timeout(20000),
    headers:{'Content-Type':'application/json', ...(token && {Authorization:'Bearer '+token})},
    body:JSON.stringify(body),
  });
  if (path === 'login' && response.status === 401) throw new Error('E-mail ou mot de passe incorrect.');
  if (!response.ok) return failure(response);
  return response.status === 204 ? null : response.json();
}

export async function confirmAttendance(token) {
  // Backend token: base64url payload + "." + hex HMAC, 40 to 600 characters (backend LinkToken).
  if (demo || !/^[A-Za-z0-9_-]+\.[0-9a-f]{64}$/.test(token) || token.length < 40 || token.length > 600) {
    throw new Error('Lien indisponible.');
  }
  const res = await fetch(authRoot+'/public/interview-links/'+token+'/confirm',{
    method:'POST', credentials:'omit', redirect:'error', cache:'no-store', referrerPolicy:'no-referrer',
    signal:AbortSignal.timeout(20000),
  });
  if (!res.ok) throw new Error('Confirmation impossible. Vérifiez le dernier lien reçu ou contactez le recruteur.');
  return res.json();
}

export async function signIn({email,password,newPassword}) {
  let tokens = await auth('login',{email:email.trim(),password});
  if (tokens.must_change_password) {
    if (!newPassword) throw Object.assign(new Error('Choisissez un nouveau mot de passe.'), {changeRequired:true});
    tokens = await auth('change-password',{current_password:password,new_password:newPassword},tokens.access_token);
  }
  const me = await auth('me',undefined,tokens.access_token);
  if (me.must_change_password || !Object.hasOwn(roles,me.role)) throw new Error('Accès indisponible.');
  session = tokens;
  return {id:me.id,role:roles[me.role],email:me.email,name:me.full_name,
    initials:me.full_name.split(/\s+/).map(w=>w[0]).slice(0,2).join('').toUpperCase()};
}

export async function signOut() {
  const old = session;
  session = refreshing = undefined;
  if (old) await auth('logout',{refresh_token:old.refresh_token},old.access_token).catch(()=>{});
}

async function renew(old) {
  if (session !== old) return;
  if (!refreshing) {
    refreshing = auth('refresh',{refresh_token:old.refresh_token}).then(tokens=>{
      if (session === old) Object.assign(old,tokens);
    }).finally(()=>{ if (session === old) refreshing = undefined; });
  }
  return refreshing;
}

/** True once a live (backend) session exists. */
export function hasSession() {
  return Boolean(session);
}

/**
 * Authenticated call to the Doxa backend (same session as the agent). Reads retry once after a token
 * refresh; writes never repeat automatically. Returns parsed JSON, or null for 204.
 */
export async function backend(path, {method = 'GET', body, headers = {}, signal} = {}) {
  const current = session;
  if (demo || !current || !path.startsWith('/')) throw new Error('Connexion requise.');
  const send = () => fetch(authRoot + path, {
    method, redirect: 'error', cache: 'no-store', signal: signal || AbortSignal.timeout(30000),
    headers: {Authorization: 'Bearer ' + current.access_token,
      ...(body !== undefined && {'Content-Type': 'application/json'}), ...headers},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const token = current.access_token;
  let response = await send();
  if (response.status === 401 && session === current) {
    if (token === current.access_token) await renew(current);
    if (method !== 'GET') throw new Error('Session renouvelée. Vérifiez l’état avant de réessayer.');
    if (session === current) response = await send();
  }
  if (!response.ok) {
    const error = await failure(response).catch(e => e);
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

export async function agent(path, body, {signal, progress} = {}) {
  const current = session;
  if (demo || !current || !/^\/[a-z]/.test(path)) throw new Error('Connexion requise.');
  const deadline = AbortSignal.timeout(150000);
  const send = () => fetch(agentRoot+path,{
    method:body ? 'POST':'GET', redirect:'error', cache:'no-store',
    signal:signal ? AbortSignal.any([signal,deadline]) : deadline,
    headers:{Authorization:'Bearer '+current.access_token,'Content-Type':'application/json',
      Accept:progress ? 'text/event-stream':'application/json'},
    body:JSON.stringify(body),
  });
  const token = current.access_token;
  let response = await send();
  if (response.status === 401 && session === current) {
    if (token === current.access_token) await renew(current);
    // Never automatically repeat a business write.
    if (body) throw new Error('Session renouvelée. Vérifiez l’état avant de réessayer.');
    if (session === current) response = await send();
  }
  if (session !== current) throw new Error('Session modifiée.');
  if (!response.ok) return failure(response);
  if (!progress) return response.json();
  if (!response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('Flux de réponse inattendu.');
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  try {
    while (true) {
      const {done,value} = await reader.read();
      buffer = (buffer + (value || '')).replace(/\r\n/g,'\n');
      const events = buffer.split('\n\n');
      buffer = events.pop();
      for (const frame of events) {
        const type = /^event:\s*(.+)$/m.exec(frame)?.[1];
        const data = frame.split('\n').filter(line=>line.startsWith('data:')).map(line=>line.slice(5)).join('\n');
        if (!data) continue;
        const item = JSON.parse(data);
        if (type === 'error') throw new Error('Demande bloquée (' + item.error + ').');
        if (type === 'status') progress(item.stage);
        if (type === 'card') progress('proposal');
        // The terminal event contains the authoritative cards. Render them only once.
        if (type === 'done' && (item.turn || item.result)) return item.turn || item.result;
      }
      if (done) throw new Error('Flux interrompu. Rouvrez la conversation avant de réessayer.');
    }
  } finally { await reader.cancel().catch(()=>{}); }
}
