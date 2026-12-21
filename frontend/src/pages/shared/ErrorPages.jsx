import { useNavigate } from 'react-router-dom';
import { ShieldAlert, FileQuestion, ArrowLeft } from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { getLandingPathForRole } from '../../config/navConfig.js';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { RecruliaMark } from '../../components/RecruliaMark.jsx';
import './ErrorPages.css';

export function ForbiddenPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const homePath = user ? getLandingPathForRole(user.role) : '/login';

  return (
    <div className="rc-error-page">
      <Card className="rc-error-page__card">
        <div className="rc-error-page__icon rc-error-page__icon--forbidden" aria-hidden="true">
          <ShieldAlert size={28} />
        </div>
        <span className="rc-label rc-error-page__code">Erreur 403</span>
        <h2 className="rc-h1">Accès refusé</h2>
        <p className="rc-error-page__desc">
          Votre profil actuel ne dispose pas des autorisations nécessaires pour consulter cet espace.
        </p>
        <div className="rc-error-page__actions">
          <Button
            variant="primary"
            icon={ArrowLeft}
            onClick={() => navigate(homePath, { replace: true })}
          >
            Revenir à mon espace
          </Button>
        </div>
      </Card>
    </div>
  );
}

export function NotFoundPage() {
  const { isAuthenticated, user } = useAuth();
  const navigate = useNavigate();
  const homePath = isAuthenticated && user ? getLandingPathForRole(user.role) : '/login';

  return (
    <div className="rc-error-page rc-error-page--standalone">
      <Card className="rc-error-page__card">
        <RecruliaMark size={40} />
        <div className="rc-error-page__icon" aria-hidden="true">
          <FileQuestion size={26} />
        </div>
        <span className="rc-label rc-error-page__code">Erreur 404</span>
        <h1 className="rc-h1">Page introuvable</h1>
        <p className="rc-error-page__desc">
          La page demandée n’existe pas ou a été déplacée dans Recrulia.
        </p>
        <div className="rc-error-page__actions">
          <Button
            variant="primary"
            icon={ArrowLeft}
            onClick={() => navigate(homePath, { replace: true })}
          >
            {isAuthenticated ? 'Revenir à mon espace' : 'Aller à la connexion'}
          </Button>
        </div>
      </Card>
    </div>
  );
}
