import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../auth/useAuth.js';
import { getLandingPathForRole } from '../config/navConfig.js';
import { ForbiddenPage } from '../pages/shared/ErrorPages.jsx';

/**
 * Redirige vers /login si l'utilisateur n'est pas connecté.
 */
export function RequireAuth({ children }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  return children;
}

/**
 * Redirige "/" vers /login (déconnecté) ou vers la page d'accueil du rôle (connecté).
 */
export function RootRedirect() {
  const { isAuthenticated, user } = useAuth();

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={getLandingPathForRole(user.role)} replace />;
}

/**
 * Garde par rôle : rend le composant associé au rôle actif ou une page 403 si non autorisé.
 */
export function RoleRoute({ viewsByRole }) {
  const { user } = useAuth();
  const View = user ? viewsByRole[user.role] : null;

  if (!View) {
    return <ForbiddenPage />;
  }

  return <View />;
}
