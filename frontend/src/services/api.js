import { MOCK_USERS } from '../data/mockUsers.js';
import { INITIAL_NOTIFICATIONS } from '../data/mockNotifications.js';

const delay = (ms = 320) => new Promise((resolve) => setTimeout(resolve, ms));

let notificationsStore = INITIAL_NOTIFICATIONS.map((item) => ({ ...item }));

/**
 * Authentification simulée.
 * Tout mot de passe non vide est accepté pour les comptes Doxa connus.
 */
export async function loginWithEmail({ email, password }) {
  await delay(380);
  const normalizedEmail = (email || '').trim().toLowerCase();
  const trimmedPassword = (password || '').trim();

  if (!normalizedEmail) {
    throw new Error('Veuillez saisir votre adresse e-mail.');
  }

  if (!trimmedPassword) {
    throw new Error('Veuillez saisir votre mot de passe.');
  }

  const user = MOCK_USERS.find((u) => u.email.toLowerCase() === normalizedEmail);
  if (!user) {
    throw new Error('Aucun compte Doxa ne correspond à cette adresse e-mail.');
  }

  return { ...user };
}

export async function logoutSession() {
  await delay(120);
  return { ok: true };
}

export async function fetchDemoUsers() {
  await delay(80);
  return MOCK_USERS.map((u) => ({ ...u }));
}

export async function fetchNotifications() {
  await delay(180);
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markNotificationAsRead(notificationId) {
  await delay(100);
  notificationsStore = notificationsStore.map((item) =>
    item.id === notificationId ? { ...item, read: true } : item,
  );
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markAllNotificationsAsRead() {
  await delay(120);
  notificationsStore = notificationsStore.map((item) => ({ ...item, read: true }));
  return notificationsStore.map((item) => ({ ...item }));
}
