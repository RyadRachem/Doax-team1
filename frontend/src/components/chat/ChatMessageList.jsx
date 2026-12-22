import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  FileSearch,
  FileText,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react';
import { APPLICATION_STAGES, EVIDENCE_TIERS } from '../../config/workflow.js';
import { describeConfirmedAction, highlightSegments } from '../../services/assistant.js';
import { confirmAiProposal } from '../../services/recruitmentService.js';
import { Button } from '../Button.jsx';
import { StatusBadge } from '../StatusBadge.jsx';
import { useToast } from '../useToast.js';
import { useChat } from './useChat.js';
import './ChatMessageList.css';

function getEvidenceClassName(evidence) {
  switch (evidence) {
    case EVIDENCE_TIERS.PRO:
      return 'rc-chat-ev--pro';
    case EVIDENCE_TIERS.ACADEMIC:
      return 'rc-chat-ev--academic';
    case EVIDENCE_TIERS.TRAINING:
      return 'rc-chat-ev--training';
    case EVIDENCE_TIERS.MENTIONED:
      return 'rc-chat-ev--mentioned';
    default:
      return 'rc-chat-ev--none';
  }
}

function EvidenceBadge({ evidence }) {
  return <span className={`rc-chat-ev ${getEvidenceClassName(evidence)}`}>{evidence}</span>;
}

function HighlightedExcerpt({ text, keywords, className = 'rc-chat-card__excerpt' }) {
  const segments = highlightSegments(text || '', keywords || []);
  return (
    <blockquote className={className}>
      {segments.length === 0 ? (
        <span>—</span>
      ) : (
        segments.map((seg, index) =>
          seg.hit ? (
            <mark key={`${seg.text}-${index}`} className="rc-chat-card__mark">
              {seg.text}
            </mark>
          ) : (
            <span key={`${seg.text}-${index}`}>{seg.text}</span>
          ),
        )
      )}
    </blockquote>
  );
}

function ConfirmationCard({ message, actor, onResolved, onApplyDraft = null }) {
  const { showToast } = useToast();
  const { action } = message;
  const [reason, setReason] = useState(action.defaultReason || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const resolution = message.resolution || null;
  const isResolved = Boolean(resolution);

  async function handleConfirm() {
    if (isResolved || busy) return;
    if (!reason.trim()) {
      setError('Le motif / la justification est obligatoire pour confirmer cette proposition.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const response = await confirmAiProposal({
        actionType: action.actionType,
        payload: action.payload,
        reason,
        confirmedBy: actor,
      });
      const resolved = {
        type: 'confirmed',
        confirmedBy: actor.name,
        summary: describeConfirmedAction(action.actionType, response.result),
      };
      onResolved(message.id, resolved);
      showToast({ tone: 'success', message: resolved.summary });
    } catch (err) {
      const text = err?.message || 'La confirmation a été refusée.';
      setError(text);
      showToast({ tone: 'error', message: text });
    } finally {
      setBusy(false);
    }
  }

  function handleCancel() {
    if (isResolved || busy) return;
    onResolved(message.id, { type: 'cancelled', confirmedBy: null, summary: '' });
    showToast({ tone: 'info', message: 'Proposition annulée. Aucune modification enregistrée.' });
  }

  return (
    <div className={`rc-chat-card rc-chat-card--confirm${isResolved ? ' rc-chat-card--resolved' : ''}`}>
      <div className="rc-chat-card__head">
        <div className="rc-chat-card__title-wrap">
          <ShieldAlert size={17} aria-hidden="true" />
          <h3 className="rc-chat-card__title">{action.title}</h3>
        </div>
        {resolution?.type === 'confirmed' ? (
          <StatusBadge tone="accepted" label="Confirmée" size="sm" />
        ) : resolution?.type === 'cancelled' ? (
          <StatusBadge tone="closed" label="Annulée" size="sm" />
        ) : (
          <StatusBadge tone="waiting" label="À confirmer" size="sm" />
        )}
      </div>

      <div className="rc-chat-card__meta">
        <p>
          <strong>Modification proposée :</strong> {action.summary}
        </p>
        <div>
          <strong>Éléments concernés :</strong>
          <ul className="rc-chat-card__list">
            {(action.affectedItems || []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <div>
          <strong>Effets :</strong>
          <ul className="rc-chat-card__list">
            {(action.effects || []).map((effect) => (
              <li key={effect}>{effect}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="rc-chat-card__reason">
        <label htmlFor={`chat-reason-${message.id}`} className="rc-label">
          {action.reasonLabel || 'Motif (obligatoire)'}
        </label>
        <textarea
          id={`chat-reason-${message.id}`}
          className="rc-chat-card__textarea"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={isResolved || busy}
        />
        <p className="rc-chat-card__hint">
          Rien n’est enregistré avant votre confirmation explicite ({actor.name}).
        </p>
      </div>

      {error ? (
        <div className="rc-chat-card__error" role="alert">
          <AlertCircle size={15} aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {resolution?.type === 'confirmed' ? (
        <div className="rc-chat-card__result rc-chat-card__result--ok" role="status">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>
            Confirmée par {resolution.confirmedBy} — {resolution.summary}
          </span>
        </div>
      ) : resolution?.type === 'cancelled' ? (
        <div className="rc-chat-card__result rc-chat-card__result--cancelled" role="status">
          <span>Proposition annulée : aucune modification enregistrée.</span>
        </div>
      ) : (
        <div className="rc-chat-card__actions">
          <Button
            variant="primary"
            size="sm"
            icon={CheckCircle2}
            onClick={handleConfirm}
            disabled={busy || !reason.trim()}
          >
            {busy ? 'Enregistrement…' : 'Confirmer'}
          </Button>
          {onApplyDraft && action.actionType === 'create_request' ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => onApplyDraft({ ...action.payload, justification: reason })}
            >
              Appliquer au formulaire
            </Button>
          ) : null}
          <Button variant="secondary" size="sm" onClick={handleCancel} disabled={busy}>
            Annuler
          </Button>
        </div>
      )}
    </div>
  );
}

function CandidateCard({ message, onOpenCv, onProposeShortlist }) {
  const { candidate } = message;
  const stageMeta = APPLICATION_STAGES[candidate.stage];
  return (
    <div className="rc-chat-card">
      <div className="rc-chat-card__cand-head">
        <div>
          <h3 className="rc-chat-card__title">{candidate.name}</h3>
          <p className="rc-chat-card__sub">
            {candidate.recruitmentTitle}
            {candidate.city ? ` · ${candidate.city}` : ''}
            {Number.isFinite(Number(candidate.experienceYears))
              ? ` · ${candidate.experienceYears} an(s)`
              : ''}
          </p>
        </div>
        <span className="rc-chat-card__match">{candidate.matchLabel}</span>
      </div>

      {stageMeta ? (
        <div>
          <StatusBadge tone={stageMeta.badge} label={stageMeta.label} size="sm" />
        </div>
      ) : null}

      <ul className="rc-chat-card__criteria">
        {(candidate.criteria || []).map((crit) => (
          <li key={crit.label} className="rc-chat-card__criterion">
            <span>{crit.label}</span>
            <EvidenceBadge evidence={crit.evidence} />
          </li>
        ))}
      </ul>

      <HighlightedExcerpt text={candidate.excerpt} keywords={candidate.keywords} />

      <div className="rc-chat-card__actions">
        <Button variant="outline" size="sm" icon={FileSearch} onClick={() => onOpenCv(candidate)}>
          Ouvrir le CV
        </Button>
        {candidate.stage === 'shortlisted' ? (
          <StatusBadge tone="accepted" label="Déjà présélectionnée" size="sm" />
        ) : candidate.canShortlist ? (
          <Button variant="primary" size="sm" icon={UserCheck} onClick={() => onProposeShortlist(candidate)}>
            Proposer la présélection
          </Button>
        ) : (
          <span className="rc-chat-card__hint">
            Statut actuel : {stageMeta?.label || candidate.stage}.
          </span>
        )}
      </div>
    </div>
  );
}

function CvPreview({ candidate, onClose }) {
  const documents = candidate.documents || [];
  return (
    <div className="rc-chat-cv-preview" role="dialog" aria-label={`CV de ${candidate.name}`}>
      <div className="rc-chat-cv-preview__head">
        <div>
          <h3 className="rc-chat-card__title">{candidate.name}</h3>
          <p className="rc-chat-card__sub">
            {candidate.recruitmentTitle}
            {candidate.city ? ` · ${candidate.city}` : ''}
          </p>
        </div>
        <button
          type="button"
          className="rc-chat-cv-preview__close"
          onClick={onClose}
          aria-label="Fermer l'aperçu du CV"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      <div className="rc-chat-cv-preview__scroll">
        <p className="rc-chat-cv-preview__sec">Extrait analysé</p>
        <HighlightedExcerpt text={candidate.excerpt || candidate.cvSummary} keywords={candidate.keywords} />

        <p className="rc-chat-cv-preview__sec">Résumé du parcours</p>
        <p className="rc-chat-cv-preview__text">{candidate.cvSummary || 'Résumé non renseigné.'}</p>

        <p className="rc-chat-cv-preview__sec">Pièces du dossier</p>
        <ul className="rc-chat-cv-preview__docs">
          {documents.length === 0 ? (
            <li>Aucune pièce listée</li>
          ) : (
            documents.map((doc) => (
              <li key={doc.name}>
                <span className="rc-chat-cv-preview__docname">
                  <FileText size={13} aria-hidden="true" />
                  {doc.name}
                </span>
                <StatusBadge
                  tone={doc.status === 'received' ? 'accepted' : 'waiting'}
                  label={doc.status === 'received' ? 'Reçue' : 'Manquante'}
                  size="sm"
                />
              </li>
            ))
          )}
        </ul>
      </div>

      <div className="rc-chat-cv-preview__foot">
        <CalendarClock size={14} aria-hidden="true" />
        <span>Reçue le {String(candidate.appliedAt || '—').slice(0, 10)} · {candidate.source || '—'}</span>
      </div>
    </div>
  );
}

/**
 * Liste partagée des messages IA (utilisée dans le popup flottant et dans l'écran dédié Manager).
 */
export function ChatMessageList({
  actor,
  starters = [],
  greeting = 'Bonjour ! Comment puis-je aider ?',
  subtitle = '',
  compact = false,
  onApplyDraft = null,
}) {
  const {
    messages,
    isThinking,
    selectedCv,
    setSelectedCv,
    submitPrompt,
    retryPrompt,
    resolveConfirmation,
    proposeShortlist,
  } = useChat();
  const listEndRef = useRef(null);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isThinking]);

  if (messages.length === 0 && !isThinking) {
    return (
      <div className={`rc-chat-empty${compact ? ' rc-chat-empty--compact' : ''}`}>
        <div className="rc-chat-msg rc-chat-msg--assistant">
          <p className="rc-chat-msg__text">{greeting}</p>
        </div>
        {subtitle ? <p className="rc-chat-empty__sub">{subtitle}</p> : null}
        {starters.length > 0 ? (
          <div className="rc-chat-starters">
            {starters.map((starter) => (
              <button
                key={starter}
                type="button"
                className="rc-chat-starter"
                onClick={() => submitPrompt(starter)}
              >
                {starter}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <>
      <div className="rc-chat-messages" aria-live="polite">
        {messages.map((msg) => {
          if (msg.type === 'user') {
            return (
              <div key={msg.id} className="rc-chat-msg rc-chat-msg--user">
                <p>{msg.text}</p>
              </div>
            );
          }
          if (msg.type === 'assistant') {
            return (
              <div key={msg.id} className="rc-chat-msg rc-chat-msg--assistant">
                <p className="rc-chat-msg__text">{msg.text}</p>
              </div>
            );
          }
          if (msg.type === 'candidate-card') {
            return (
              <CandidateCard
                key={msg.id}
                message={msg}
                onOpenCv={(cand) => setSelectedCv(cand)}
                onProposeShortlist={proposeShortlist}
              />
            );
          }
          if (msg.type === 'confirmation-card') {
            return (
              <ConfirmationCard
                key={msg.id}
                message={msg}
                actor={actor}
                onResolved={resolveConfirmation}
                onApplyDraft={onApplyDraft}
              />
            );
          }
          if (msg.type === 'error') {
            return (
              <div key={msg.id} className="rc-chat-error" role="alert">
                <div className="rc-chat-error__text">
                  <AlertCircle size={16} aria-hidden="true" />
                  <span>{msg.text}</span>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => retryPrompt(msg.id, msg.retryPrompt)}
                >
                  Réessayer
                </Button>
              </div>
            );
          }
          return null;
        })}

        {isThinking ? (
          <div className="rc-chat-thinking" aria-label="Analyse en cours">
            <span className="rc-chat-thinking__dot" />
            <span className="rc-chat-thinking__dot" />
            <span className="rc-chat-thinking__dot" />
            <span>Analyse en cours…</span>
          </div>
        ) : null}

        <div ref={listEndRef} />
      </div>

      {selectedCv ? (
        <CvPreview candidate={selectedCv} onClose={() => setSelectedCv(null)} />
      ) : null}
    </>
  );
}
