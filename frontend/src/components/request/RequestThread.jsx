import { useState } from 'react';
import { MessageSquare, Send } from 'lucide-react';
import { Button } from '../Button.jsx';
import { useToast } from '../useToast.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { commentOnRequest } from '../../services/live/actions.js';

const KIND = { comment: null, return: 'Modifications demandées', reject: 'Refus' };

/**
 * Private manager <-> DRH discussion attached to one request (backend /requests/{id}/comments).
 * Each message names its author, role, date and the request version it refers to; the other side is
 * notified by the backend. The manager's own AI conversation is never shown here.
 */
export function RequestThread({ recId, placeholder = 'Votre message…', title = 'Échanges avec la DRH' }) {
  const { comments = [] } = useRecruitmentStore();
  const { showToast } = useToast();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const thread = comments.filter((c) => c.recruitmentId === recId);

  async function send(event) {
    event.preventDefault();
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true);
    setError('');
    try {
      await commentOnRequest({ id: recId, text: body });
      setText('');
      showToast({ message: 'Message envoyé.', tone: 'success' });
    } catch (e) {
      setError(e?.message || 'Message non envoyé.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rc-stack-sm" aria-label={title} style={{ marginTop: 'var(--space-4)' }}>
      <div className="rc-row" style={{ gap: 6 }}>
        <MessageSquare size={16} aria-hidden="true" />
        <strong>{title}</strong>
        <span className="rc-muted">({thread.length})</span>
      </div>
      {thread.length === 0 ? <p className="rc-muted" style={{ margin: 0 }}>Aucun message pour l’instant.</p> : (
        <ol className="rc-stack-sm" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {thread.map((c) => (
            <li key={c.id} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border)',
              background: c.authorRole === 'hr' ? 'var(--surface, #fff)' : '#f5f6fb' }}>
              <div className="rc-muted" style={{ fontSize: 12 }}>
                <strong>{c.author}</strong> · {c.role} · {c.date}
                {c.version ? ` · version ${c.version}` : ''}
                {KIND[c.kind] ? ` · ${KIND[c.kind]}` : ''}
              </div>
              <div style={{ whiteSpace: 'pre-wrap' }}>{c.text}</div>
            </li>
          ))}
        </ol>
      )}
      {error ? <p role="alert" className="rc-alert rc-alert--warning" style={{ margin: 0 }}>{error}</p> : null}
      <form className="rc-row" style={{ gap: 8 }} onSubmit={send}>
        <input className="rc-input-inline" style={{ flex: 1 }} aria-label={placeholder} placeholder={placeholder}
          value={text} maxLength={5000} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" variant="secondary" size="sm" icon={Send} disabled={busy || !text.trim()} loading={busy}>
          Envoyer
        </Button>
      </form>
    </section>
  );
}
