import { createContext, useContext } from 'react';

export const ChatContext = createContext(null);

export function useChat() {
  const ctx = useContext(ChatContext);
  if (!ctx) {
    throw new Error('useChat doit être utilisé dans un ChatProvider.');
  }
  return ctx;
}
