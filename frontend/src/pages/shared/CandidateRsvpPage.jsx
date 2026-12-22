import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Calendar, CheckCircle2, Clock } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { respondToRsvpToken, useRecruitmentStore } from '../../services/recruitmentService.js';

/**
 * Lien sécurisé à accès limité pour la confirmation ou le report d'entretien par un candidat.
 * Aucun compte candidat, aucune connexion et aucun tableau de bord candidat ne sont créés.
 */
import { confirmAttendance, demo } from '../../services/agentApi.js';

export default function CandidateRsvpPage() {
  const { token } = useParams();
  return demo ? <DemoRsvp /> : <LiveRsvp key={token} token={token} />;
}

function LiveRsvp({token}) {
  const [slot,setSlot] = useState(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  async function confirm() {
    if (busy || slot) return;
    setBusy(true);
    setError('');
    try { setSlot(await confirmAttendance(token)); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <main style={{maxWidth:520,margin:'12vh auto',padding:20}}>
    <Card><div className="rc-stack">
      <h1>Votre entretien</h1>
      {slot ? <p role="status">Présence confirmée · {new Date(slot.starts_at).toLocaleString('fr-FR',
        {timeZone:'Africa/Algiers'})} (heure d’Alger) · {slot.location}</p> : <>
        <p>Vérifiez le créneau dans votre invitation avant de confirmer votre présence.</p>
        <Button disabled={busy} onClick={confirm}>{busy ? 'Confirmation…' : 'Confirmer ma présence'}</Button>
        <p>Pour demander un autre créneau, contactez votre recruteur.</p>
      </>}
      {error && <p role="alert">{error}</p>}
    </div></Card>
  </main>;
}

function DemoRsvp() {
  const { token } = useParams();
  const { interviews, recruitments } = useRecruitmentStore();
  const [note, setNote] = useState('');
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  const interview = interviews.find((i) => i.rsvpToken === token);
  const recruitment = interview
    ? recruitments.find((r) => r.id === interview.recruitmentId)
    : null;

  function handleReply(reply) {
    setError('');
    setFeedback('');
    try {
      respondToRsvpToken({ token, reply, note });
      setFeedback(
        reply === 'accepted'
          ? 'Votre confirmation a bien été enregistrée. L’équipe Doxa vous remercie.'
          : 'Vos disponibilités alternatives ont été transmises à l’évaluateur interne.',
      );
    } catch (err) {
      setError(err?.message || 'Impossible d’enregistrer votre réponse.');
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 'var(--space-6)',
        background: 'var(--bg)',
      }}
    >
      <Card style={{ maxWidth: 560, width: '100%' }}>
        {!interview ? (
          <div className="rc-stack">
            <h1>Lien d&apos;entretien invalide ou expiré</h1>
            <p className="rc-muted">
              Ce lien sécurisé à accès limité ne correspond à aucun entretien actif.
            </p>
          </div>
        ) : (
          <div className="rc-stack">
            <div className="rc-row-between">
              <span className="rc-pill">Doxa · Accès limité entretien</span>
              <StatusBadge
                status={
                  interview.candidateReply === 'accepted'
                    ? 'accepted'
                    : interview.candidateReply === 'change_requested'
                      ? 'returned'
                      : 'waiting'
                }
                label={
                  interview.candidateReply === 'accepted'
                    ? 'Confirmé'
                    : interview.candidateReply === 'change_requested'
                      ? 'Autre créneau demandé'
                      : 'En attente de confirmation'
                }
              />
            </div>

            <div>
              <h1>{recruitment?.title || interview.recruitmentId}</h1>
              <p className="rc-muted">
                Candidat : <strong>{interview.candidateName}</strong> · {interview.type}
              </p>
            </div>

            <div
              style={{
                padding: 'var(--space-4)',
                borderRadius: 'var(--radius)',
                border: '1px solid var(--border)',
                background: 'var(--surface)',
              }}
            >
              <div className="rc-row" style={{ gap: 8 }}>
                <Calendar size={16} aria-hidden="true" />
                <strong>
                  {interview.date} à {interview.time} ({interview.durationMinutes || 60} min)
                </strong>
              </div>
              <div className="rc-row" style={{ gap: 8, marginTop: 6 }}>
                <Clock size={16} aria-hidden="true" />
                <span className="rc-muted">{interview.modality}</span>
              </div>
            </div>

            {feedback ? (
              <div className="rc-alert rc-alert--info">
                <CheckCircle2 size={16} aria-hidden="true" />
                <span>{feedback}</span>
              </div>
            ) : null}

            {error ? (
              <div className="rc-alert rc-alert--warning">
                <span>{error}</span>
              </div>
            ) : null}

            <div className="rc-stack-sm">
              <Button variant="primary" onClick={() => handleReply('accepted')}>
                Confirmer ce créneau
              </Button>
              <textarea
                className="rc-textarea"
                placeholder="Si ce créneau ne convient pas, indiquez vos prochaines disponibilités..."
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <Button variant="secondary" onClick={() => handleReply('change_requested')}>
                Proposer d&apos;autres disponibilités
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
