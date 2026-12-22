import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAuth } from '../../auth/useAuth.js';
import { sendAssistantPrompt } from '../../services/assistant.js';
import { useToast } from '../useToast.js';
import { ChatContext } from './useChat.js';

export function ChatProvider({ children }) {
  const { user } = useAuth();
  const { showToast } = useToast();

  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [selectedCv, setSelectedCv] = useState(null);

  // Réinitialise la discussion lorsqu'on change d'utilisateur ou de rôle
  useEffect(() => {
    setMessages([]);
    setInputValue('');
    setIsThinking(false);
    setSelectedCv(null);
  }, [user?.id, user?.role]);

  const submitPrompt = useCallback(
    async (rawPrompt) => {
      const prompt = String(rawPrompt || '').trim();
      if (!prompt || isThinking || !user) return;

      const userMsg = {
        id: `usr-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        type: 'user',
        text: prompt,
      };
      setMessages((prev) => [...prev, userMsg]);
      setInputValue('');
      setIsThinking(true);

      try {
        const replies = await sendAssistantPrompt({
          role: user.role,
          prompt,
          actor: user,
        });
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
    },
    [isThinking, user],
  );

  const retryPrompt = useCallback(
    (messageId, promptText) => {
      setMessages((prev) => prev.filter((m) => m.id !== messageId));
      submitPrompt(promptText);
    },
    [submitPrompt],
  );

  const resolveConfirmation = useCallback((messageId, resolution) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, resolution } : m)),
    );
  }, []);

  const proposeShortlist = useCallback(
    (candidate) => {
      if (!user) return;
      const evidenceText = (candidate.criteria || [])
        .map((c) => `${c.label} : ${c.evidence}`)
        .join(' ; ');
      const defaultReason =
        `Preuves au regard de la grille — ${evidenceText}.` +
        (candidate.excerpt ? ` Extrait du CV : « ${candidate.excerpt} »` : '');

      const action = {
        actionType: 'shortlist_candidate',
        title: `Présélectionner ${candidate.name}`,
        summary: `La candidature de ${candidate.name} (${candidate.recruitmentTitle}) passerait au statut « Présélectionnée » avec la justification ci-dessous.`,
        payload: { candidateId: candidate.id },
        defaultReason,
        reasonLabel: 'Justification de la présélection (obligatoire)',
        effects: [
          'La candidature passe « Présélectionnée » ; la justification est conservée dans son historique.',
          `La piste d’audit enregistre la confirmation humaine (« confirmé par ${user.name} »).`,
          'La candidature pourra être transmise au Responsable et à l’Évaluateur interne (étape 6).',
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
    },
    [user, showToast],
  );

  const resetConversation = useCallback(() => {
    setMessages([]);
    setSelectedCv(null);
    setInputValue('');
  }, []);

  const value = useMemo(
    () => ({
      messages,
      inputValue,
      setInputValue,
      isThinking,
      selectedCv,
      setSelectedCv,
      submitPrompt,
      retryPrompt,
      resolveConfirmation,
      proposeShortlist,
      resetConversation,
    }),
    [
      messages,
      inputValue,
      isThinking,
      selectedCv,
      submitPrompt,
      retryPrompt,
      resolveConfirmation,
      proposeShortlist,
      resetConversation,
    ],
  );

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}
