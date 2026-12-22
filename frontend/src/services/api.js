import { MOCK_USERS } from '../data/mockUsers.js';
import { INITIAL_NOTIFICATIONS } from '../data/mockNotifications.js';
import { backend, demo } from './agentApi.js';

/* Live mode: the bell shows the backend's notifications for the signed-in user. */
function ago(iso) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 60) return `Il y a ${minutes} min`;
  if (minutes < 1440) return `Il y a ${Math.round(minutes / 60)} h`;
  return `Il y a ${Math.round(minutes / 1440)} j`;
}
const ENTITY_PATH = { request: '/recrutements/' };
async function liveNotifications() {
  const page = await backend('/notifications?page=1&page_size=50');
  return (page.items || []).map((n) => ({
    id: n.id,
    title: String(n.kind || 'Notification').replace(/_/g, ' '),
    description: n.message,
    time: ago(n.created_at),
    read: Boolean(n.read_at),
    path: ENTITY_PATH[n.entity_type] && n.entity_id ? ENTITY_PATH[n.entity_type] + n.entity_id : null,
  }));
}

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
  if (!demo) return liveNotifications().catch(() => []);
  await delay(180);
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markNotificationAsRead(notificationId) {
  if (!demo) {
    await backend(`/notifications/${notificationId}/read`, { method: 'POST', body: {} }).catch(() => {});
    return liveNotifications().catch(() => []);
  }
  await delay(100);
  notificationsStore = notificationsStore.map((item) =>
    item.id === notificationId ? { ...item, read: true } : item,
  );
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markAllNotificationsAsRead() {
  if (!demo) {
    await backend('/notifications/read-all', { method: 'POST', body: {} }).catch(() => {});
    return liveNotifications().catch(() => []);
  }
  await delay(120);
  notificationsStore = notificationsStore.map((item) => ({ ...item, read: true }));
  return notificationsStore.map((item) => ({ ...item }));
}
