import { useCallback, useMemo, useState } from 'react';
import { loginWithEmail, logoutSession } from '../services/api.js';
import { MOCK_USERS } from '../data/mockUsers.js';
import { AuthContext } from './useAuth.js';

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
  const [user, setUser] = useState(() => readStoredUser());

  const persistUser = useCallback((nextUser) => {
    setUser(nextUser);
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
    async ({ email, password }) => {
      const authenticated = await loginWithEmail({ email, password });
      persistUser(authenticated);
      return authenticated;
    },
    [persistUser],
  );

  const logout = useCallback(async () => {
    await logoutSession();
    persistUser(null);
  }, [persistUser]);

  const switchDemoRole = useCallback(
    (roleKey) => {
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
