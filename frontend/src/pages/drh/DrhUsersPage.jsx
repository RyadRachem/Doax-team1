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
  createUserAccount,
  revokeDelegation,
  setUserActive,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';
import { demo } from '../../services/agentApi.js';
import { guardSubmit } from '../../components/guardSubmit.js';

const ACCOUNT_ROLES = [
  { value: 'manager', label: 'Responsable' },
  { value: 'recruiter', label: 'Recruteur' },
  { value: 'internal_evaluator', label: 'Évaluateur interne' },
  { value: 'assessor', label: 'Évaluateur opérationnel' },
  { value: 'hr', label: 'DRH' },
];

/** Live mode: accounts are created in the backend (POST /users); the person changes the password at first login. */
function CreateAccountCard() {
  const { showToast } = useToast();
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('recruiter');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!fullName.trim() || !email.trim()) {
      showToast({ message: 'Renseignez le nom et l’e-mail.', tone: 'error' });
      return;
    }
    setBusy(true);
    try {
      const out = await createUserAccount({ fullName: fullName.trim(), email: email.trim(), role, temporaryPassword: password || undefined });
      setCreated({ email: out?.user?.email || out?.email || email.trim(), password: out?.temporary_password || password });
      showToast({ message: `Compte créé pour ${fullName.trim()}. Mot de passe à changer à la première connexion.`, tone: 'success' });
      setFullName(''); setEmail(''); setPassword('');
    } catch {
      // the backend's message is already shown as an error toast
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <h2 style={{ marginBottom: 'var(--space-4)' }}>Créer un compte</h2>
      <form className="rc-stack" onSubmit={guardSubmit(handleSubmit)}>
        <FormField id="acc-name" label="Nom complet" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        <FormField id="acc-email" label="E-mail professionnel" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        <FormField id="acc-role" label="Rôle">
          <select id="acc-role" className="rc-field__input" value={role} onChange={(e) => setRole(e.target.value)}>
            {ACCOUNT_ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </FormField>
        <FormField
          id="acc-password"
          label="Mot de passe temporaire (10 caractères minimum, vide = généré)"
          type="text"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Button type="submit" variant="primary" icon={UserPlus} disabled={busy}>
          {busy ? 'Création…' : 'Créer le compte'}
        </Button>
      </form>
      {created ? (
        <div className="rc-alert rc-alert--info" role="status" style={{ marginTop: 'var(--space-4)' }}>
          <span>
            Identifiants à transmettre : <strong>{created.email}</strong> · mot de passe temporaire{' '}
            <strong>{created.password}</strong> (à changer à la première connexion).
          </span>
        </div>
      ) : null}
    </Card>
  );
}

export default function DrhUsersPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { users, delegations } = useRecruitmentStore();

  const [toUser, setToUser] = useState('Inès Mansouri');
  const [scope, setScope] = useState('Validation des offres standards');
  const [endDate, setEndDate] = useState('2026-12-31');

  async function handleCreateDelegation(e) {
    e.preventDefault();
    if (!scope.trim() || !endDate) {
      showToast({ message: 'Renseignez le périmètre et la date de fin.', tone: 'error' });
      return;
    }
    try {
      await createDelegation({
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
    } catch (err) {
      showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' });
    }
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

      <div className="rc-dash-grid">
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
                    <td>
                      <StatusBadge status={u.active === false ? 'closed' : 'accepted'} label={u.active === false ? 'Désactivé' : 'Actif'} />
                      {!demo && u.id !== user?.id ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => Promise.resolve(setUserActive({ userId: u.id, version: u.version, active: u.active === false }))
                            .then(() => showToast({ message: u.active === false ? 'Compte réactivé.' : 'Compte désactivé.', tone: 'success' }))
                            .catch((err) => showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' }))}
                        >
                          {u.active === false ? 'Réactiver' : 'Désactiver'}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {!demo ? <CreateAccountCard /> : null}

        {demo ? <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Délégations temporaires</h2>
          <form className="rc-stack" onSubmit={guardSubmit(handleCreateDelegation)}>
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
                    onClick={async () => {
                      try {
                        await revokeDelegation(del.id, user?.name || 'Samira Haddad');
                        showToast({ message: 'Délégation révoquée.', tone: 'info' });
                      } catch (err) {
                        showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' });
                      }
                    }}
                  >
                    Révoquer
                  </Button>
                ) : null}
              </div>
              );
            })}
          </div>
        </Card> : null}
      </div>
    </div>
  );
}
