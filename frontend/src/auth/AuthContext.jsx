import { useCallback, useMemo, useState } from 'react';
import { loginWithEmail, logoutSession } from '../services/api.js';
import { MOCK_USERS } from '../data/mockUsers.js';
import { AuthContext } from './useAuth.js';
import { demo, signIn, signOut } from '../services/agentApi.js';
import { loadLive } from '../services/live/data.js';
import { clearLiveState } from '../services/store.js';

const STORAGE_KEY = 'recrutia_auth_user';

function readStoredUser() {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || !parsed.email || !parsed.role) {
      window.sessionStorage.removeItem(STORAGE_KEY);
      return null;
    }
    // Règle 12 : expiration automatique lorsque la mission / affectation arrive à terme
    if (parsed.assignmentExpiresAt) {
      const todayIso = new Date().toISOString().slice(0, 10);
      if (parsed.assignmentExpiresAt < todayIso) {
        window.sessionStorage.removeItem(STORAGE_KEY);
        return null;
      }
    }
    return parsed;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => demo ? readStoredUser() : null);

  const persistUser = useCallback((nextUser) => {
    setUser(nextUser);
    if (!demo) return;
    try {
      if (nextUser) {
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(nextUser));
      } else {
        window.sessionStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // Ignore storage quota errors in restricted environments
    }
  }, []);

  const login = useCallback(
    async ({ email, password, newPassword }) => {
      const authenticated = demo ? await loginWithEmail({ email, password })
        : await signIn({ email, password, newPassword });
      if (!demo) {
        // Live mode: every page reads backend data; load it before the first page renders.
        await loadLive(authenticated).catch((error) => {
          window.dispatchEvent(new CustomEvent('doxa:live-error', { detail: error?.message || String(error) }));
        });
      }
      persistUser(authenticated);
      return authenticated;
    },
    [persistUser],
  );

  const logout = useCallback(async () => {
    persistUser(null);
    if (!demo) clearLiveState();
    await (demo ? logoutSession() : signOut());
  }, [persistUser]);

  const switchDemoRole = useCallback(
    (roleKey) => {
      if (!demo) return null;
      const targetUser = MOCK_USERS.find((u) => u.role === roleKey);
      if (!targetUser) return null;
      persistUser({ ...targetUser });
      return targetUser;
    },
    [persistUser],
  );

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      login,
      logout,
      switchDemoRole,
    }),
    [user, login, logout, switchDemoRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
