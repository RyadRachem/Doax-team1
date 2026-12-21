import { ArrowRight } from 'lucide-react';
import { useChat } from './useChat.js';
import './ChatComposer.css';

/**
 * Zone de saisie partagée fidèle à la maquette TC/ :
 * champ arrondi + bouton d'envoi circulaire orange avec flèche.
 */
export function ChatComposer({
  placeholder = 'Écrivez votre question…',
  inputId = 'rc-chat-input',
}) {
  const { inputValue, setInputValue, isThinking, submitPrompt } = useChat();

  function handleSubmit(event) {
    event.preventDefault();
    submitPrompt(inputValue);
  }

  function handleKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      submitPrompt(inputValue);
    }
  }

  return (
    <form className="rc-chat-composer" onSubmit={handleSubmit}>
      <label htmlFor={inputId} className="rc-sr-only">
        {placeholder}
      </label>
      <textarea
        id={inputId}
        className="rc-chat-composer__input"
        rows={1}
        placeholder={placeholder}
        value={inputValue}
        onChange={(e) => setInputValue(e.target.value)}
        onKeyDown={handleKeyDown}
      />
      <button
        type="submit"
        className="rc-chat-composer__send"
        disabled={!inputValue.trim() || isThinking}
        aria-label="Envoyer la question"
      >
        <ArrowRight size={18} strokeWidth={2.4} aria-hidden="true" />
      </button>
    </form>
  );
}
