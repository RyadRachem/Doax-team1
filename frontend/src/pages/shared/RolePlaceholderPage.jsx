import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { Button } from '../../components/Button.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { getRoleMeta } from '../../config/navConfig.js';
import './RolePlaceholderPage.css';

export function RolePlaceholderPage({ title, description, recruitmentId }) {
  const { user } = useAuth();
  const roleMeta = getRoleMeta(user?.role);

  return (
    <div className="rc-placeholder">
      <Card className="rc-placeholder__card">
        <div className="rc-placeholder__head">
          <StatusBadge status="progress" label={`Espace ${roleMeta?.label ?? ''}`} />
          <h2 className="rc-h1">{title}</h2>
        </div>

        <p className="rc-placeholder__desc">{description}</p>

        {recruitmentId ? (
          <p className="rc-small rc-placeholder__meta">
            Référence de dossier : <strong>{recruitmentId}</strong>
          </p>
        ) : (
          <div className="rc-placeholder__links">
            <Link to="/recrutements/rec-clientele" className="rc-placeholder__link">
              <span>Voir un exemple de fiche recrutement</span>
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <Link to="/styleguide" className="rc-placeholder__link">
              <span>Ouvrir le guide de style (/styleguide)</span>
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
          </div>
        )}

        <div>
          <Button variant="secondary" onClick={() => window.history.back()}>
            Retour
          </Button>
        </div>
      </Card>
    </div>
  );
}
