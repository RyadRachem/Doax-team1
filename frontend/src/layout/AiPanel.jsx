import { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  AlertCircle,
  CheckCircle2,
  Clock,
  FileSearch,
  RotateCcw,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import { getRoleMeta } from '../config/navConfig.js';
import { EVIDENCE_LEVELS, sendAssistantPrompt } from '../services/assistant.js';
import { CirclesMark } from '../components/CirclesMark.jsx';
import { Button } from '../components/Button.jsx';
import { StatusBadge } from '../components/StatusBadge.jsx';
import { useToast } from '../components/useToast.js';
import './AiPanel.css';

function getEvidenceClassName(evidence) {
  switch (evidence) {
    case EVIDENCE_LEVELS.PRO_PROJECT:
      return 'rc-evidence--pro';
    case EVIDENCE_LEVELS.ACADEMIC_PROJECT:
      return 'rc-evidence--academic';
    case EVIDENCE_LEVELS.TRAINING_ONLY:
      return 'rc-evidence--training';
    case EVIDENCE_LEVELS.MENTIONED_ONLY:
      return 'rc-evidence--mentioned';
    default:
      return 'rc-evidence--none';
  }
}

function formatCountdown(secondsLeft) {
  const mins = Math.floor(secondsLeft / 60);
  const secs = secondsLeft % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function ConfirmationMessageCard({ message, onResolve }) {
  const { showToast } = useToast();
  const { action } = message;
  const [reason, setReason] = useState(action.defaultReason || '');
  const [secondsLeft, setSecondsLeft] = useState(action.expiresInSeconds ?? 120);
  const [resolution, setResolution] = useState(message.resolution || null); // 'confirmed' | 'cancelled' | 'expired'

  useEffect(() => {
    if (resolution) return undefined;
    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          window.clearInterval(timer);
          setResolution('expired');
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resolution]);

  const isDisabled = Boolean(resolution);

  function handleConfirm() {
    if (isDisabled) return;
    setResolution('confirmed');
    onResolve(message.id, 'confirmed');
    showToast({
      tone: 'success',
      message: `Action confirmée : ${action.title}.`,
    });
  }

  function handleCancel() {
    if (isDisabled) return;
    setResolution('cancelled');
    onResolve(message.id, 'cancelled');
    showToast({
      tone: 'info',
      message: 'Proposition annulée. Aucune modification enregistrée.',
    });
  }

  return (
    <div className="rc-ai-card rc-ai-card--confirm">
      <div className="rc-ai-card__confirm-head">
        <div className="rc-ai-card__confirm-title-wrap">
          <ShieldAlert size={18} aria-hidden="true" />
          <h3 className="rc-ai-card__title">{action.title}</h3>
        </div>
        {resolution === 'confirmed' ? (
          <StatusBadge status="accepted" label="Confirmée" />
        ) : resolution === 'cancelled' ? (
          <StatusBadge status="closed" label="Annulée" />
        ) : resolution === 'expired' ? (
          <StatusBadge status="returned" label="Expirée" />
        ) : (
          <span className="rc-ai-card__timer" aria-label="Délai d'expiration">
            <Clock size={14} aria-hidden="true" />
            <span>{formatCountdown(secondsLeft)}</span>
          </span>
        )}
      </div>

      <div className="rc-ai-card__meta-block">
        <p className="rc-ai-card__meta-line">
          <strong>Modification :</strong> {action.changeSummary}
        </p>
        <div className="rc-ai-card__meta-line">
          <strong>Éléments concernés :</strong>
          <ul className="rc-ai-card__affected">
            {action.affectedItems.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <p className="rc-ai-card__meta-line">
          <strong>Effets :</strong> {action.effects}
        </p>
      </div>

      <div className="rc-ai-card__reason">
        <label htmlFor={`reason-${message.id}`} className="rc-label">
          {action.reasonLabel}
        </label>
        <textarea
          id={`reason-${message.id}`}
          className="rc-ai-card__textarea"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={isDisabled}
        />
      </div>

      <div className="rc-ai-card__actions">
        <Button
          variant="primary"
          size="sm"
          onClick={handleConfirm}
          disabled={isDisabled || !reason.trim()}
        >
          Confirmer
        </Button>
        <Button variant="secondary" size="sm" onClick={handleCancel} disabled={isDisabled}>
          Annuler
        </Button>
      </div>
    </div>
  );
}

export function AiPanel({ isOpen, onClose }) {
  const { user } = useAuth();
  const { showToast } = useToast();
  const roleMeta = getRoleMeta(user?.role);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [selectedCv, setSelectedCv] = useState(null);
  const listEndRef = useRef(null);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isThinking]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        if (selectedCv) {
          setSelectedCv(null);
        } else {
          onClose();
        }
      }
    }
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose, selectedCv]);

  if (!isOpen || !roleMeta?.hasAiPanel) {
    return null;
  }

  async function submitPrompt(rawPrompt) {
    const prompt = rawPrompt.trim();
    if (!prompt || isThinking) return;

    const userMsg = {
      id: `usr-${Date.now()}`,
      type: 'user',
      text: prompt,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInputValue('');
    setIsThinking(true);

    try {
      const replies = await sendAssistantPrompt({ role: user.role, prompt });
      setMessages((prev) => [...prev, ...replies]);
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          type: 'error',
          text:
            error instanceof Error
              ? error.message
              : "Une erreur s'est produite lors de la génération.",
          retryPrompt: prompt,
        },
      ]);
    } finally {
      setIsThinking(false);
    }
  }

  function handleFormSubmit(event) {
    event.preventDefault();
    submitPrompt(inputValue);
  }

  function handleKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      submitPrompt(inputValue);
    }
  }

  function handleRetry(messageId, retryPrompt) {
    setMessages((prev) => prev.filter((m) => m.id !== messageId));
    submitPrompt(retryPrompt);
  }

  function handleConfirmResolution(messageId, resolution) {
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, resolution } : m)),
    );
  }

  function handleShortlistCandidate(candidate) {
    showToast({
      tone: 'success',
      message: `${candidate.name} ajouté(e) à la présélection (simulation).`,
    });
  }

  return (
    <>
      <div
        className="rc-ai-backdrop"
        onClick={onClose}
        aria-hidden="true"
      />

      <aside
        id="rc-ai-panel"
        className="rc-ai-panel"
        aria-label="Assistant IA Recrutia"
      >
        <div className="rc-ai-panel__head">
          <div className="rc-ai-panel__head-title">
            <h2 className="rc-h2">Assistant Recrutia</h2>
          </div>
          <div className="rc-ai-panel__head-actions">
            {messages.length > 0 ? (
              <button
                type="button"
                className="rc-ai-panel__icon-btn"
                onClick={() => setMessages([])}
                aria-label="Nouvelle conversation"
                title="Nouvelle conversation"
              >
                <RotateCcw size={18} aria-hidden="true" />
              </button>
            ) : null}
            <button
              type="button"
              className="rc-ai-panel__icon-btn"
              onClick={onClose}
              aria-label="Fermer l'assistant IA"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="rc-ai-panel__body">
          {messages.length === 0 && !isThinking ? (
            <div className="rc-ai-panel__empty">
              <CirclesMark size={96} />
              <h3 className="rc-ai-panel__empty-title">
                Comment puis-je vous aider ?
              </h3>
              <div className="rc-ai-panel__starters">
                {roleMeta.aiStarters.map((starter) => (
                  <button
                    key={starter}
                    type="button"
                    className="rc-ai-panel__starter-chip"
                    onClick={() => submitPrompt(starter)}
                  >
                    {starter}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="rc-ai-panel__messages" aria-live="polite">
              {messages.map((msg) => {
                if (msg.type === 'user') {
                  return (
                    <div key={msg.id} className="rc-ai-msg rc-ai-msg--user">
                      <p>{msg.text}</p>
                    </div>
                  );
                }

                if (msg.type === 'assistant') {
                  return (
                    <div key={msg.id} className="rc-ai-msg rc-ai-msg--assistant">
                      <p className="rc-ai-msg__text">{msg.text}</p>
                    </div>
                  );
                }

                if (msg.type === 'candidate-card') {
                  const { candidate } = msg;
                  return (
                    <div key={msg.id} className="rc-ai-card">
                      <div className="rc-ai-card__cand-head">
                        <div>
                          <h3 className="rc-ai-card__title">{candidate.name}</h3>
                          <p className="rc-ai-card__role">{candidate.role}</p>
                        </div>
                        <span className="rc-ai-card__match">{candidate.matchLabel}</span>
                      </div>

                      <ul className="rc-ai-card__criteria">
                        {candidate.criteria.map((crit) => (
                          <li key={crit.label} className="rc-ai-card__criterion">
                            <span className="rc-ai-card__criterion-label">{crit.label}</span>
                            <span
                              className={`rc-evidence ${getEvidenceClassName(crit.evidence)}`}
                            >
                              {crit.evidence}
                            </span>
                          </li>
                        ))}
                      </ul>

                      <blockquote className="rc-ai-card__excerpt">
                        <mark className="rc-ai-card__mark">{candidate.excerpt}</mark>
                      </blockquote>

                      <div className="rc-ai-card__actions">
                        <Button
                          variant="secondary"
                          size="sm"
                          icon={FileSearch}
                          onClick={() => setSelectedCv(candidate)}
                        >
                          Ouvrir le CV
                        </Button>
                        <Button
                          variant="primary"
                          size="sm"
                          icon={UserCheck}
                          onClick={() => handleShortlistCandidate(candidate)}
                        >
                          Présélectionner
                        </Button>
                      </div>
                    </div>
                  );
                }

                if (msg.type === 'confirmation-card') {
                  return (
                    <ConfirmationMessageCard
                      key={msg.id}
                      message={msg}
                      onResolve={handleConfirmResolution}
                    />
                  );
                }

                if (msg.type === 'error') {
                  return (
                    <div key={msg.id} className="rc-ai-error" role="alert">
                      <div className="rc-ai-error__text">
                        <AlertCircle size={18} aria-hidden="true" />
                        <span>{msg.text}</span>
                      </div>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => handleRetry(msg.id, msg.retryPrompt)}
                      >
                        Réessayer
                      </Button>
                    </div>
                  );
                }

                return null;
              })}

              {isThinking ? (
                <div className="rc-ai-thinking" aria-label="Analyse en cours">
                  <span className="rc-ai-thinking__dot" />
                  <span className="rc-ai-thinking__dot" />
                  <span className="rc-ai-thinking__dot" />
                  <span className="rc-small">Réflexion en cours…</span>
                </div>
              ) : null}

              <div ref={listEndRef} />
            </div>
          )}
        </div>

        {selectedCv ? (
          <div className="rc-ai-cv-preview" role="dialog" aria-label={`CV de ${selectedCv.name}`}>
            <div className="rc-ai-cv-preview__head">
              <div>
                <h3 className="rc-ai-card__title">{selectedCv.name}</h3>
                <p className="rc-small rc-ai-card__role">{selectedCv.role}</p>
              </div>
              <button
                type="button"
                className="rc-ai-panel__icon-btn"
                onClick={() => setSelectedCv(null)}
                aria-label="Fermer l'aperçu du CV"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <p className="rc-small">
              Extrait mis en évidence dans le dossier :
            </p>
            <blockquote className="rc-ai-card__excerpt">
              <mark className="rc-ai-card__mark">{selectedCv.excerpt}</mark>
            </blockquote>
            <div className="rc-ai-cv-preview__foot">
              <CheckCircle2 size={16} aria-hidden="true" />
              <span className="rc-small">Aperçu complet disponible dans l’espace Candidatures.</span>
            </div>
          </div>
        ) : null}

        <form className="rc-ai-composer rc-on-navy" data-surface="navy" onSubmit={handleFormSubmit}>
          <label htmlFor="rc-ai-input" className="rc-sr-only">
            Posez votre question à l’assistant
          </label>
          <textarea
            id="rc-ai-input"
            className="rc-ai-composer__input"
            rows={1}
            placeholder="Posez votre question…"
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
          />
          <button
            type="submit"
            className="rc-ai-composer__send"
            disabled={!inputValue.trim() || isThinking}
            aria-label="Envoyer la question"
          >
            <ArrowUp size={20} strokeWidth={2.5} aria-hidden="true" />
          </button>
        </form>
      </aside>
    </>
  );
}
