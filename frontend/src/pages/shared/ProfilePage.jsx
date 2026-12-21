import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { getRoleMeta } from '../../config/navConfig.js';
import { Card } from '../../components/Card.jsx';
import { Avatar } from '../../components/Avatar.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { Button } from '../../components/Button.jsx';
import './ProfilePage.css';

export default function ProfilePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const roleMeta = getRoleMeta(user?.role);

  async function handleLogout() {
    await logout();
    navigate('/login', { replace: true });
  }

  return (
    <div className="rc-profile">
      <Card className="rc-profile__card">
        <div className="rc-profile__head">
          <Avatar initials={user?.initials} tone="cream" size="lg" name={user?.name} />
          <div className="rc-profile__identity">
            <h2 className="rc-h1">{user?.name}</h2>
            <p className="rc-profile__job">{user?.jobTitle}</p>
            <div className="rc-profile__badges">
              <StatusBadge status="accepted" label={roleMeta?.label ?? user?.role} />
            </div>
          </div>
        </div>

        <dl className="rc-profile__details">
          <div className="rc-profile__row">
            <dt className="rc-label">Adresse e-mail</dt>
            <dd>{user?.email}</dd>
          </div>
          <div className="rc-profile__row">
            <dt className="rc-label">Direction</dt>
            <dd>{user?.department}</dd>
          </div>
          <div className="rc-profile__row">
            <dt className="rc-label">Assistant IA</dt>
            <dd>{roleMeta?.hasAiPanel ? 'Activé pour ce rôle' : 'Non activé pour ce rôle'}</dd>
          </div>
        </dl>

        <div className="rc-profile__actions">
          <Button variant="secondary" icon={LogOut} onClick={handleLogout}>
            Se déconnecter
          </Button>
        </div>
      </Card>
    </div>
  );
}
