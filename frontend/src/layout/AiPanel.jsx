import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  FileSearch,
  FileText,
  RotateCcw,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import { getRoleMeta } from '../config/navConfig.js';
import { APPLICATION_STAGES, EVIDENCE_TIERS } from '../config/workflow.js';
import {
  describeConfirmedAction,
  highlightSegments,
  sendAssistantPrompt,
} from '../services/assistant.js';
import { confirmAiProposal } from '../services/recruitmentService.js';
import { RecruliaMark } from '../components/RecruliaMark.jsx';
import { Button } from '../components/Button.jsx';
import { StatusBadge } from '../components/StatusBadge.jsx';
import { useToast } from '../components/useToast.js';
import './AiPanel.css';

function getEvidenceClassName(evidence) {
  switch (evidence) {
    case EVIDENCE_TIERS.PRO:
      return 'rc-evidence--pro';
    case EVIDENCE_TIERS.ACADEMIC:
      return 'rc-evidence--academic';
    case EVIDENCE_TIERS.TRAINING:
      return 'rc-evidence--training';
    case EVIDENCE_TIERS.MENTIONED:
      return 'rc-evidence--mentioned';
    default:
      return 'rc-evidence--none';
  }
}

function EvidenceBadge({ evidence }) {
  return <span className={`rc-evidence ${getEvidenceClassName(evidence)}`}>{evidence}</span>;
}

/** Extrait de CV avec surlignage des mots-clés de la requête (preuves). */
function HighlightedExcerpt({ text, keywords, className = 'rc-ai-card__excerpt' }) {
  const segments = highlightSegments(text || '', keywords || []);
  return (
    <blockquote className={className}>
      {segments.length === 0 ? (
        <span>—</span>
      ) : (
        segments.map((seg, index) =>
          seg.hit ? (
            <mark key={`${seg.text}-${index}`} className="rc-ai-card__mark">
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

/* -------------------------------------------------------------------------- */
/* Carte de proposition soumise à confirmation humaine explicite              */
/* -------------------------------------------------------------------------- */

export function ConfirmationMessageCard({ message, actor, onResolved }) {
  const { showToast } = useToast();
  const { action } = message;
  const [reason, setReason] = useState(action.defaultReason || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const resolution = message.resolution || null;
  const isResolved = Boolean(resolution);

  function handleConfirm() {
    if (isResolved || busy) return;
    if (!reason.trim()) {
      setError('Le motif / la justification est obligatoire pour confirmer cette proposition.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const response = confirmAiProposal({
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
    <div className={`rc-ai-card rc-ai-card--confirm${isResolved ? ' rc-ai-card--resolved' : ''}`}>
      <div className="rc-ai-card__confirm-head">
        <div className="rc-ai-card__confirm-title-wrap">
          <ShieldAlert size={18} aria-hidden="true" />
          <h3 className="rc-ai-card__title">{action.title}</h3>
        </div>
        {resolution?.type === 'confirmed' ? (
          <StatusBadge tone="accepted" label="Confirmée" />
        ) : resolution?.type === 'cancelled' ? (
          <StatusBadge tone="closed" label="Annulée" />
        ) : (
          <StatusBadge tone="waiting" label="À confirmer" />
        )}
      </div>

      <div className="rc-ai-card__meta-block">
        <p className="rc-ai-card__meta-line">
          <strong>Modification proposée :</strong> {action.summary}
        </p>
        <div className="rc-ai-card__meta-line">
          <strong>Éléments concernés :</strong>
          <ul className="rc-ai-card__affected">
            {(action.affectedItems || []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
        <p className="rc-ai-card__meta-line">
          <strong>Effets :</strong>
        </p>
        <ul className="rc-ai-card__affected">
          {(action.effects || []).map((effect) => (
            <li key={effect}>{effect}</li>
          ))}
        </ul>
      </div>

      <div className="rc-ai-card__reason">
        <label htmlFor={`reason-${message.id}`} className="rc-label">
          {action.reasonLabel || 'Motif (obligatoire)'}
        </label>
        <textarea
          id={`reason-${message.id}`}
          className="rc-ai-card__textarea"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={isResolved || busy}
        />
        <p className="rc-ai-card__hint">
          Proposition préparée par l’assistant IA. Rien n’est enregistré avant votre confirmation : l’audit
          mentionnera « proposé par Assistant IA » et « confirmé par {actor.name} ».
        </p>
      </div>

      {error ? (
        <div className="rc-ai-card__error" role="alert">
          <AlertCircle size={16} aria-hidden="true" />
          <span>{error}</span>
        </div>
      ) : null}

      {resolution?.type === 'confirmed' ? (
        <div className="rc-ai-card__result rc-ai-card__result--ok" role="status">
          <CheckCircle2 size={16} aria-hidden="true" />
          <span>
            Confirmée par {resolution.confirmedBy} — {resolution.summary}
          </span>
        </div>
      ) : resolution?.type === 'cancelled' ? (
        <div className="rc-ai-card__result rc-ai-card__result--cancelled" role="status">
          <span>Proposition annulée : aucune modification n’a été enregistrée.</span>
        </div>
      ) : (
        <div className="rc-ai-card__actions">
          <Button
            variant="primary"
            size="sm"
            icon={CheckCircle2}
            onClick={handleConfirm}
            disabled={busy || !reason.trim()}
          >
            {busy ? 'Enregistrement…' : 'Confirmer'}
          </Button>
          <Button variant="secondary" size="sm" onClick={handleCancel} disabled={busy}>
            Annuler
          </Button>
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Carte candidat (recherche CV I3)                                           */
/* -------------------------------------------------------------------------- */

function CandidateCard({ message, onOpenCv, onProposeShortlist }) {
  const { candidate } = message;
  const stageMeta = APPLICATION_STAGES[candidate.stage];
  return (
    <div className="rc-ai-card">
      <div className="rc-ai-card__cand-head">
        <div>
          <h3 className="rc-ai-card__title">{candidate.name}</h3>
          <p className="rc-ai-card__role">
            {candidate.recruitmentTitle}
            {candidate.city ? ` · ${candidate.city}` : ''}
            {Number.isFinite(Number(candidate.experienceYears))
              ? ` · ${candidate.experienceYears} an(s) d’expérience`
              : ''}
          </p>
        </div>
        <span className="rc-ai-card__match">{candidate.matchLabel}</span>
      </div>

      {stageMeta ? (
        <div className="rc-ai-card__stage">
          <StatusBadge tone={stageMeta.badge} label={stageMeta.label} size="sm" />
        </div>
      ) : null}

      <ul className="rc-ai-card__criteria">
        {(candidate.criteria || []).map((crit) => (
          <li key={crit.label} className="rc-ai-card__criterion">
            <span className="rc-ai-card__criterion-label">{crit.label}</span>
            <EvidenceBadge evidence={crit.evidence} />
          </li>
        ))}
      </ul>

      <HighlightedExcerpt text={candidate.excerpt} keywords={candidate.keywords} />

      <div className="rc-ai-card__actions">
        <Button variant="secondary" size="sm" icon={FileSearch} onClick={() => onOpenCv(candidate)}>
          Ouvrir le CV
        </Button>
        {candidate.stage === 'shortlisted' ? (
          <StatusBadge tone="purple" label="Déjà présélectionnée" />
        ) : candidate.canShortlist ? (
          <Button variant="primary" size="sm" icon={UserCheck} onClick={() => onProposeShortlist(candidate)}>
            Proposer la présélection
          </Button>
        ) : (
          <span className="rc-ai-card__hint">
            Présélection indisponible depuis le statut « {stageMeta?.label || candidate.stage} ».
          </span>
        )}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Aperçu du CV (dossier candidat)                                            */
/* -------------------------------------------------------------------------- */

function CvPreview({ candidate, onClose }) {
  const documents = candidate.documents || [];
  return (
    <div className="rc-ai-cv-preview" role="dialog" aria-label={`CV de ${candidate.name}`}>
      <div className="rc-ai-cv-preview__head">
        <div>
          <h3 className="rc-ai-card__title">{candidate.name}</h3>
          <p className="rc-small rc-ai-card__role">
            {candidate.recruitmentTitle}
            {candidate.city ? ` · ${candidate.city}` : ''}
          </p>
        </div>
        <button
          type="button"
          className="rc-ai-panel__icon-btn"
          onClick={onClose}
          aria-label="Fermer l'aperçu du CV"
        >
          <X size={18} aria-hidden="true" />
        </button>
      </div>

      <div className="rc-ai-cv-preview__scroll">
        <p className="rc-ai-cv-preview__sec-title">Extrait analysé (mots-clés surlignés)</p>
        <HighlightedExcerpt
          text={candidate.excerpt || candidate.cvSummary}
          keywords={candidate.keywords}
          className="rc-ai-card__excerpt rc-ai-cv-preview__excerpt"
        />

        <p className="rc-ai-cv-preview__sec-title">Résumé du parcours</p>
        <p className="rc-ai-cv-preview__text">{candidate.cvSummary || 'Résumé non renseigné.'}</p>

        <p className="rc-ai-cv-preview__sec-title">Niveau de preuve par compétence</p>
        <ul className="rc-ai-cv-preview__list">
          {(candidate.criteria || []).map((crit) => (
            <li key={crit.label}>
              <span>{crit.label}</span>
              <EvidenceBadge evidence={crit.evidence} />
            </li>
          ))}
        </ul>

        <p className="rc-ai-cv-preview__sec-title">Pièces du dossier</p>
        <ul className="rc-ai-cv-preview__list">
          {documents.length === 0 ? (
            <li>
              <span>Aucune pièce listée</span>
            </li>
          ) : (
            documents.map((doc) => (
              <li key={doc.name}>
                <span className="rc-ai-cv-preview__doc">
                  <FileText size={14} aria-hidden="true" />
                  {doc.name}
                </span>
                <StatusBadge
                  tone={doc.status === 'received' ? 'success' : 'warning'}
                  label={doc.status === 'received' ? 'Reçue' : 'Manquante'}
                />
              </li>
            ))
          )}
        </ul>
      </div>

      <div className="rc-ai-cv-preview__foot">
        <CalendarClock size={16} aria-hidden="true" />
        <span className="rc-small">
          Reçue le {String(candidate.appliedAt || '—').slice(0, 10)} · source : {candidate.source || '—'} ·
          dossier complet dans l’espace Candidatures.
        </span>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Panneau assistant                                                          */
/* -------------------------------------------------------------------------- */

function ChatbotLauncherIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <path
        d="M14 3.5C7.925 3.5 3 7.75 3 13c0 2.34.97 4.48 2.58 6.13L4.4 23.6a.75.75 0 0 0 1.03.87l4.38-1.93c1.3.42 2.71.66 4.19.66 6.075 0 11-4.25 11-9.5S20.075 3.5 14 3.5Z"
        fill="#FFFFFF"
      />
      <path
        d="M14 7.7l1.05 3.15L18.2 11.9l-3.15 1.05L14 16.1l-1.05-3.15L9.8 11.9l3.15-1.05L14 7.7Z"
        fill="#090623"
      />
    </svg>
  );
}

import { demo } from '../services/agentApi.js';
import { AgentWorkspace } from '../components/agent/AgentWorkspace.jsx';

export function AiPanel(props) {
  const { user } = useAuth();
  const [opened, setOpened] = useState(false);
  useEffect(() => { if (props.isOpen) setOpened(true); }, [props.isOpen]);
  if (demo) return <DemoPanel {...props} />;
  if (!getRoleMeta(user?.role)?.hasAiPanel) return null;
  const { isOpen, onToggle, onClose } = props;
  return <>
    {isOpen && <div className="rc-ai-backdrop" onClick={onClose} aria-hidden="true" />}
    <aside id="rc-ai-panel" className="rc-ai-panel live-panel" style={isOpen ? undefined : {display:'none'}}
      aria-label="Assistant Recrulia" onKeyDown={event => { if (event.key === 'Escape') onClose(); }}>
      {(opened || isOpen) && <AgentWorkspace key={user.id} role={user.role} onClose={onClose} />}
    </aside>
    <button type="button" className="rc-ai-launcher" aria-expanded={isOpen} aria-controls="rc-ai-panel"
      aria-label="Assistant Recrulia" onClick={onToggle}><ChatbotLauncherIcon /></button>
  </>;
}

function DemoPanel({ isOpen, onToggle, onClose }) {
  const { user } = useAuth();
  const { showToast } = useToast();
  const roleMeta = getRoleMeta(user?.role);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [selectedCv, setSelectedCv] = useState(null);
  const listEndRef = useRef(null);

  // Nouvelle session de conversation à chaque changement d'utilisateur / de rôle
  useEffect(() => {
    setMessages([]);
    setSelectedCv(null);
    setInputValue('');
  }, [user?.id, user?.role]);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isThinking]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        if (selectedCv) setSelectedCv(null);
        else onClose();
      }
    }
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose, selectedCv]);

  if (!roleMeta?.hasAiPanel) {
    return null;
  }

  async function submitPrompt(rawPrompt) {
    const prompt = String(rawPrompt || '').trim();
    if (!prompt || isThinking) return;

    const userMsg = { id: `usr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, type: 'user', text: prompt };
    setMessages((prev) => [...prev, userMsg]);
    setInputValue('');
    setIsThinking(true);

    try {
      const replies = await sendAssistantPrompt({ role: user.role, prompt, actor: user });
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

  function handleResolved(messageId, resolution) {
    setMessages((prev) => prev.map((m) => (m.id === messageId ? { ...m, resolution } : m)));
  }

  function handleProposeShortlist(candidate) {
    const evidenceText = (candidate.criteria || [])
      .map((c) => `${c.label} : ${c.evidence}`)
      .join(' ; ');
    const defaultReason =
      `Preuves au regard de la grille — ${evidenceText}.` +
      (candidate.excerpt ? ` Extrait du CV : « ${candidate.excerpt} »` : '');

    const action = {
      actionType: 'shortlist_candidate',
      title: `Présélectionner ${candidate.name}`,
      summary: `La candidature de ${candidate.name} (${candidate.recruitmentTitle}) passerait au statut « Présélectionnée » avec la justification ci-dessous, au regard des preuves du CV.`,
      payload: { candidateId: candidate.id },
      defaultReason,
      reasonLabel: 'Justification de la présélection (obligatoire — preuves au regard de la grille)',
      effects: [
        'La candidature passe « Présélectionnée » ; la justification est conservée dans son historique propre.',
        'La piste d’audit enregistre la confirmation humaine (« confirmé par ' + user.name + ' ») et la proposition de l’assistant IA.',
        'La candidature pourra être transmise au Responsable (avis) et à l’Évaluateur interne (plan d’évaluation) à l’étape 6.',
      ],
      affectedItems: [
        `Candidat : ${candidate.name} — ${candidate.recruitmentTitle}`,
        `Adéquation estimée : ${candidate.matchLabel}`,
      ],
    };

    setMessages((prev) => [
      ...prev,
      {
        id: `conf-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        type: 'confirmation-card',
        action,
      },
    ]);
    showToast({
      tone: 'info',
      message: 'Proposition de présélection préparée : relisez la justification puis confirmez.',
    });
  }

  function renderMessage(msg) {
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
      return (
        <CandidateCard
          key={msg.id}
          message={msg}
          onOpenCv={(candidate) => setSelectedCv(candidate)}
          onProposeShortlist={handleProposeShortlist}
        />
      );
    }
    if (msg.type === 'confirmation-card') {
      return (
        <ConfirmationMessageCard key={msg.id} message={msg} actor={user} onResolved={handleResolved} />
      );
    }
    if (msg.type === 'error') {
      return (
        <div key={msg.id} className="rc-ai-error" role="alert">
          <div className="rc-ai-error__text">
            <AlertCircle size={18} aria-hidden="true" />
            <span>{msg.text}</span>
          </div>
          <Button variant="secondary" size="sm" onClick={() => handleRetry(msg.id, msg.retryPrompt)}>
            Réessayer
          </Button>
        </div>
      );
    }
    return null;
  }

  return (
    <>
      {isOpen ? (
        <>
          <div className="rc-ai-backdrop" onClick={onClose} aria-hidden="true" />

          <aside id="rc-ai-panel" className="rc-ai-panel" aria-label="Assistant IA Recrulia">
            <div className="rc-ai-panel__head rc-on-navy" data-surface="navy">
              <div className="rc-ai-panel__head-title">
                <h2 className="rc-ai-panel__title">Assistant Recrulia</h2>
              </div>
              <div className="rc-ai-panel__head-actions">
                {messages.length > 0 ? (
                  <button
                    type="button"
                    className="rc-ai-panel__icon-btn"
                    onClick={() => {
                      setMessages([]);
                      setSelectedCv(null);
                    }}
                    aria-label="Nouvelle conversation"
                    title="Nouvelle conversation"
                  >
                    <RotateCcw size={17} aria-hidden="true" />
                  </button>
                ) : null}
                <button
                  type="button"
                  className="rc-ai-panel__icon-btn"
                  onClick={onClose}
                  aria-label="Fermer l'assistant IA"
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="rc-ai-panel__body">
              {messages.length === 0 && !isThinking ? (
                <div className="rc-ai-panel__empty">
                  <RecruliaMark size={52} />
                  <h3 className="rc-ai-panel__empty-title">Bonjour ! Comment puis-je aider ?</h3>
                  <p className="rc-small">
                    {roleMeta.aiStarterTitle} — je prépare, vous confirmez.
                  </p>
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
                  {messages.map(renderMessage)}

                  {isThinking ? (
                    <div className="rc-ai-thinking" aria-label="Analyse en cours">
                      <span className="rc-ai-thinking__dot" />
                      <span className="rc-ai-thinking__dot" />
                      <span className="rc-ai-thinking__dot" />
                      <span className="rc-small">Analyse en cours…</span>
                    </div>
                  ) : null}

                  <div ref={listEndRef} />
                </div>
              )}
            </div>

            {selectedCv ? <CvPreview candidate={selectedCv} onClose={() => setSelectedCv(null)} /> : null}

            <form className="rc-ai-composer" onSubmit={handleFormSubmit}>
              <label htmlFor="rc-ai-input" className="rc-sr-only">
                Écrivez votre question
              </label>
              <textarea
                id="rc-ai-input"
                className="rc-ai-composer__input"
                rows={1}
                placeholder="Écrivez votre question…"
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
                <ArrowRight size={19} strokeWidth={2.4} aria-hidden="true" />
              </button>
            </form>
          </aside>
        </>
      ) : null}

      <button
        type="button"
        className={`rc-ai-launcher ${isOpen ? 'rc-ai-launcher--open' : ''}`.trim()}
        onClick={onToggle || onClose}
        aria-expanded={isOpen}
        aria-controls="rc-ai-panel"
        aria-label={isOpen ? "Fermer l'assistant Recrulia" : "Ouvrir l'assistant Recrulia"}
        title="Assistant Recrulia"
      >
        <ChatbotLauncherIcon />
      </button>
    </>
  );
}
