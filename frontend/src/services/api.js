import { MOCK_USERS } from '../data/mockUsers.js';
import { INITIAL_NOTIFICATIONS } from '../data/mockNotifications.js';
import { backend, demo } from './agentApi.js';
import { notificationPath, notificationTitle } from './notificationLinks.js';

/* Live mode: the bell shows the backend's notifications for the signed-in user. Errors are thrown so the
   header can say the list is unavailable instead of showing an empty one. */
const AT = new Intl.DateTimeFormat('fr-FR', {
  timeZone: 'Africa/Algiers', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
});
function ago(iso) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return 'À l’instant';
  if (minutes < 60) return `Il y a ${minutes} min`;
  if (minutes < 1440) return `Il y a ${Math.round(minutes / 60)} h`;
  return AT.format(new Date(iso));
}
async function liveNotifications(role) {
  const page = await backend('/notifications?page=1&page_size=50');
  return (page.items || []).map((n) => ({
    id: n.id,
    kind: n.kind,
    title: notificationTitle(n.kind),
    description: n.message,
    time: ago(n.created_at),
    at: n.created_at ? AT.format(new Date(n.created_at)) : '',
    read: Boolean(n.read_at),
    path: notificationPath(n, role),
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

export async function fetchNotifications(role) {
  if (!demo) return liveNotifications(role);
  await delay(180);
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markNotificationAsRead(notificationId, role) {
  if (!demo) {
    await backend(`/notifications/${notificationId}/read`, { method: 'POST', body: {} });
    return liveNotifications(role);
  }
  await delay(100);
  notificationsStore = notificationsStore.map((item) =>
    item.id === notificationId ? { ...item, read: true } : item,
  );
  return notificationsStore.map((item) => ({ ...item }));
}

export async function markAllNotificationsAsRead(role) {
  if (!demo) {
    await backend('/notifications/read-all', { method: 'POST', body: {} });
    return liveNotifications(role);
  }
  await delay(120);
  notificationsStore = notificationsStore.map((item) => ({ ...item, read: true }));
  return notificationsStore.map((item) => ({ ...item }));
}
