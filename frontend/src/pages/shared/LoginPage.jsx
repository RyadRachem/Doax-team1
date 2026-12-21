import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, AlertCircle } from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { ROLE_CONFIG, getLandingPathForRole } from '../../config/navConfig.js';
import { getDemoUsers } from '../../data/mockUsers.js';
import { CirclesMark } from '../../components/CirclesMark.jsx';
import { FormField } from '../../components/FormField.jsx';
import { Button } from '../../components/Button.jsx';
import { useToast } from '../../components/useToast.js';
import './LoginPage.css';

const VALUE_PILLS = [
  '9 étapes structurées',
  '5 espaces métiers',
  'Décision collégiale',
];

export default function LoginPage() {
  const { user, isAuthenticated, login, switchDemoRole } = useAuth();
  const demoUsers = getDemoUsers();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({ email: '', password: '' });
  const [authError, setAuthError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  if (isAuthenticated && user) {
    return <Navigate to={getLandingPathForRole(user.role)} replace />;
  }

  function validateForm() {
    const nextErrors = { email: '', password: '' };
    const trimmedEmail = email.trim();

    if (!trimmedEmail) {
      nextErrors.email = 'L’adresse e-mail est obligatoire.';
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      nextErrors.email = 'Veuillez saisir une adresse e-mail valide.';
    }

    if (!password.trim()) {
      nextErrors.password = 'Le mot de passe est obligatoire.';
    }

    setFieldErrors(nextErrors);
    return !nextErrors.email && !nextErrors.password;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setAuthError('');

    if (!validateForm()) {
      return;
    }

    setIsSubmitting(true);
    try {
      const authenticatedUser = await login({ email, password });
      navigate(getLandingPathForRole(authenticatedUser.role), { replace: true });
    } catch (error) {
      setAuthError(
        error instanceof Error
          ? error.message
          : 'Impossible de vous connecter. Veuillez réessayer.',
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleDemoLogin(roleKey) {
    const nextUser = switchDemoRole(roleKey);
    if (nextUser) {
      navigate(getLandingPathForRole(nextUser.role), { replace: true });
    }
  }

  function handleForgotPassword() {
    showToast({
      tone: 'info',
      message: 'Contactez l’équipe RH Doxa pour réinitialiser votre accès.',
    });
  }

  return (
    <div className="rc-login">
      <section className="rc-login__brand-panel rc-on-navy" data-surface="navy">
        <div className="rc-login__brand-content">
          <div className="rc-login__logo">
            <CirclesMark size={28} decorative={false} label="Recrutia" />
            <span className="rc-login__wordmark">Recrutia</span>
          </div>

          <div className="rc-login__copy">
            <h1 className="rc-display rc-login__headline">
              Le recrutement, du besoin à la décision.
            </h1>
            <p className="rc-login__subtext">
              Un espace adapté à chaque rôle.
            </p>
            <ul className="rc-login__pills" aria-label="Points clés de la plateforme">
              {VALUE_PILLS.map((pill) => (
                <li key={pill} className="rc-login__pill">
                  {pill}
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="rc-login__motif-wrap" aria-hidden="true">
          <CirclesMark size={480} className="rc-login__motif" />
        </div>
      </section>

      <main className="rc-login__form-panel">
        <div className="rc-login__card">
          <div className="rc-login__card-head">
            <h2 className="rc-h1">Connexion</h2>
            <p className="rc-small rc-login__card-sub">
              Accédez à votre espace Doxa avec vos identifiants professionnels.
            </p>
          </div>

          {authError ? (
            <div className="rc-login__alert" role="alert">
              <AlertCircle size={18} aria-hidden="true" />
              <span>{authError}</span>
            </div>
          ) : null}

          <form className="rc-login__form" onSubmit={handleSubmit} noValidate>
            <FormField
              id="login-email"
              label="Adresse e-mail"
              type="email"
              autoComplete="email"
              placeholder="prenom@doxa.dz"
              value={email}
              error={fieldErrors.email}
              onChange={(e) => {
                setEmail(e.target.value);
                if (fieldErrors.email) {
                  setFieldErrors((prev) => ({ ...prev, email: '' }));
                }
                if (authError) setAuthError('');
              }}
              required
            />

            <FormField
              id="login-password"
              label="Mot de passe"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              placeholder="Saisissez votre mot de passe"
              value={password}
              error={fieldErrors.password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password) {
                  setFieldErrors((prev) => ({ ...prev, password: '' }));
                }
                if (authError) setAuthError('');
              }}
              endAdornment={
                <button
                  type="button"
                  className="rc-login__toggle-pw"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={
                    showPassword
                      ? 'Masquer le mot de passe'
                      : 'Afficher le mot de passe'
                  }
                  aria-pressed={showPassword}
                >
                  {showPassword ? (
                    <EyeOff size={18} aria-hidden="true" />
                  ) : (
                    <Eye size={18} aria-hidden="true" />
                  )}
                </button>
              }
              required
            />

            <div className="rc-login__actions-meta">
              <button
                type="button"
                className="rc-login__forgot"
                onClick={handleForgotPassword}
              >
                Mot de passe oublié ?
              </button>
            </div>

            <Button
              type="submit"
              variant="primary"
              fullWidth
              loading={isSubmitting}
            >
              {isSubmitting ? 'Connexion en cours…' : 'Se connecter'}
            </Button>
          </form>

          <div className="rc-login__demo">
            <p className="rc-label">Accès démonstration — 5 espaces internes</p>
            <p className="rc-small rc-muted">
              Aucun espace candidat : les candidats sont des dossiers pilotés par les équipes
              internes. Choisissez un rôle pour ouvrir son espace (mot de passe libre pour la
              connexion par e-mail).
            </p>
            <div className="rc-login__demo-list">
              {demoUsers.map((demoUser) => (
                <button
                  key={demoUser.id}
                  type="button"
                  className="rc-login__demo-btn"
                  onClick={() => handleDemoLogin(demoUser.role)}
                >
                  <span className="rc-login__demo-role">
                    {ROLE_CONFIG[demoUser.role]?.label ?? demoUser.role}
                  </span>
                  <span className="rc-login__demo-name">
                    {demoUser.name} · {demoUser.email}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
