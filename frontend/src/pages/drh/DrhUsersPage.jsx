import { useState } from 'react';
import { ShieldCheck, UserPlus, XCircle } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { FormField } from '../../components/FormField.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import {
  createDelegation,
  revokeDelegation,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

export default function DrhUsersPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { users, delegations } = useRecruitmentStore();

  const [toUser, setToUser] = useState('Inès Mansouri');
  const [scope, setScope] = useState('Validation des offres standards');
  const [endDate, setEndDate] = useState('2026-12-31');

  function handleCreateDelegation(e) {
    e.preventDefault();
    if (!scope.trim() || !endDate) {
      showToast({ message: 'Renseignez le périmètre et la date de fin.', tone: 'error' });
      return;
    }
    createDelegation({
      fromUser: user?.name || 'Samira Haddad',
      toUser,
      scope: scope.trim(),
      endDate,
      actor: user?.name || 'Samira Haddad',
    });
    showToast({
      message: `Délégation temporaire accordée à ${toUser} jusqu'au ${endDate}.`,
      tone: 'success',
    });
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Utilisateurs et accès</h1>
          <p className="rc-page-header__subtitle">
            Gestion des comptes internes par rôle et délégations temporaires avec date de fin.
          </p>
        </div>
      </div>

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Comptes internes actifs</h2>
          <div className="rc-table-wrap">
            <table className="rc-table">
              <thead>
                <tr>
                  <th>Nom</th>
                  <th>Rôle</th>
                  <th>Direction</th>
                  <th>Statut</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <strong>{u.name}</strong>
                      <div className="rc-muted">{u.email}</div>
                    </td>
                    <td><span className="rc-pill">{u.jobTitle}</span></td>
                    <td>{u.department}</td>
                    <td><StatusBadge status="accepted" label="Actif" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Délégations temporaires</h2>
          <form className="rc-stack" onSubmit={handleCreateDelegation}>
            <FormField id="del-to" label="Bénéficiaire">
              <select
                id="del-to"
                className="rc-field__input"
                value={toUser}
                onChange={(e) => setToUser(e.target.value)}
              >
                {users.map((u) => (
                  <option key={u.id} value={u.name}>
                    {u.name} ({u.jobTitle})
                  </option>
                ))}
              </select>
            </FormField>
            <FormField
              id="del-scope"
              label="Périmètre délégué"
              value={scope}
              onChange={(e) => setScope(e.target.value)}
            />
            <FormField
              id="del-end"
              label="Date de fin automatique"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
            <Button type="submit" variant="primary" icon={UserPlus}>
              Accorder la délégation
            </Button>
          </form>

          <div className="rc-stack-sm" style={{ marginTop: 'var(--space-6)' }}>
            {delegations.map((del) => {
              const todayIso = new Date().toISOString().slice(0, 10);
              const isExpired = Boolean(del.endDate && del.endDate < todayIso);
              const isEffectivelyActive = del.active && !isExpired;
              return (
              <div
                key={del.id}
                style={{
                  padding: 'var(--space-3)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                }}
              >
                <div className="rc-row-between">
                  <span className="rc-row" style={{ gap: 6 }}>
                    <ShieldCheck size={16} aria-hidden="true" />
                    <strong>{del.toUser}</strong>
                  </span>
                  <StatusBadge
                    status={isEffectivelyActive ? 'accepted' : 'closed'}
                    label={
                      isEffectivelyActive
                        ? `Jusqu'au ${del.endDate}`
                        : isExpired
                          ? `Expirée (${del.endDate})`
                          : 'Révoquée'
                    }
                  />
                </div>
                <div className="rc-muted" style={{ marginTop: 4 }}>{del.scope}</div>
                {isEffectivelyActive ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    icon={XCircle}
                    style={{ marginTop: 'var(--space-2)' }}
                    onClick={() => {
                      revokeDelegation(del.id, user?.name || 'Samira Haddad');
                      showToast({ message: 'Délégation révoquée.', tone: 'info' });
                    }}
                  >
                    Révoquer
                  </Button>
                ) : null}
              </div>
              );
            })}
          </div>
        </Card>
      </div>
    </div>
  );
}
