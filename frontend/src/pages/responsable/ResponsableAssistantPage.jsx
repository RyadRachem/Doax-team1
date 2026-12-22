import { useEffect, useRef, useState } from 'react';
import { AlertCircle, ArrowRight, RotateCcw } from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { getRoleMeta } from '../../config/navConfig.js';
import { sendAssistantPrompt } from '../../services/assistant.js';
import { RecruliaMark } from '../../components/RecruliaMark.jsx';
import { Button } from '../../components/Button.jsx';
import { ConfirmationMessageCard } from '../../layout/AiPanel.jsx';
import '../../layout/AiPanel.css';
import './ResponsableAssistantPage.css';

import { demo } from '../../services/agentApi.js';
import { AgentWorkspace } from '../../components/agent/AgentWorkspace.jsx';

export default function ResponsableAssistantPage() {
  const { user } = useAuth();
  return demo ? <DemoAssistant /> : <AgentWorkspace key={user.id} role={user.role} />;
}

function DemoAssistant() {
  const { user } = useAuth();
  const roleMeta = getRoleMeta(user?.role);

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const listEndRef = useRef(null);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isThinking]);

  async function submitPrompt(rawPrompt) {
    const prompt = String(rawPrompt || '').trim();
    if (!prompt || isThinking) return;

    const userMsg = {
      id: `usr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      type: 'user',
      text: prompt,
    };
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
    if (msg.type === 'confirmation-card') {
      return (
        <ConfirmationMessageCard
          key={msg.id}
          message={msg}
          actor={user}
          onResolved={handleResolved}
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
          <Button variant="secondary" size="sm" onClick={() => handleRetry(msg.id, msg.retryPrompt)}>
            Réessayer
          </Button>
        </div>
      );
    }
    return null;
  }

  return (
    <div className="rc-page rc-assistant-page">
      <header className="rc-page-header">
        <div className="rc-page-header__main">
          <h1 className="rc-h1">Assistant IA</h1>
          <p className="rc-page-header__subtitle">
            {roleMeta?.aiStarterTitle || 'Assistant de demande de recrutement'} — je prépare, vous
            confirmez.
          </p>
        </div>
        {messages.length > 0 ? (
          <div className="rc-page-header__actions">
            <Button
              variant="secondary"
              size="sm"
              icon={RotateCcw}
              onClick={() => setMessages([])}
            >
              Nouvelle conversation
            </Button>
          </div>
        ) : null}
      </header>

      <section className="rc-assistant-shell" aria-label="Conversation avec l'assistant Recrulia">
        <div className="rc-assistant-shell__body">
          {messages.length === 0 && !isThinking ? (
            <div className="rc-assistant-empty">
              <RecruliaMark size={56} />
              <h2 className="rc-assistant-empty__title">Bonjour ! Comment puis-je aider ?</h2>
              <p className="rc-assistant-empty__desc">
                Rédigez une demande de recrutement, consultez l’avancement de vos dossiers ou
                identifiez les compétences clés — toute soumission reste soumise à votre
                confirmation.
              </p>
              <div className="rc-assistant-starters">
                {(roleMeta?.aiStarters || []).map((starter) => (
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
            <div className="rc-assistant-messages" aria-live="polite">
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

        <form className="rc-ai-composer rc-assistant-composer" onSubmit={handleFormSubmit}>
          <label htmlFor="rc-assistant-input" className="rc-sr-only">
            Écrivez votre question
          </label>
          <textarea
            id="rc-assistant-input"
            className="rc-ai-composer__input"
            rows={1}
            placeholder="Décrivez votre besoin de recrutement ou posez une question…"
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
      </section>
    </div>
  );
}
