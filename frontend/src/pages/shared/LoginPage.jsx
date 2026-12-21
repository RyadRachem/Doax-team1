import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, AlertCircle, ChevronDown } from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { ROLE_CONFIG, getLandingPathForRole } from '../../config/navConfig.js';
import { getDemoUsers } from '../../data/mockUsers.js';
import { useToast } from '../../components/useToast.js';
import { useI18n } from '../../i18n/index.jsx';
import './LoginPage.css';

function RecruliaMark() {
  return (
    <svg
      className="rc-login-mark"
      width="56"
      height="56"
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="Recrulia"
    >
      <path
        d="M18 50V14H34C42.284 14 48 18.8 48 26.2C48 31.8 44.6 35.8 39.2 37.4L49 50H39.4L30.8 38.4H26.4V50H18ZM26.4 31.4H33.2C37.2 31.4 39.6 29.4 39.6 26.2C39.6 22.8 37.2 21 33.2 21H26.4V31.4Z"
        fill="#4F7DFF"
      />
      <path
        d="M12 48C20 56 36 58 51 48"
        stroke="#FF8500"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export default function LoginPage() {
  const { user, isAuthenticated, login, switchDemoRole } = useAuth();
  const { tr } = useI18n();
  const demoUsers = getDemoUsers();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showDemo, setShowDemo] = useState(false);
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
          : 'E-mail ou mot de passe incorrect. Veuillez réessayer et réinitialiser votre mot de passe si nécessaire.',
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
    <div className="rc-login-screen">
      <div className="rc-login-screen__glow" aria-hidden="true" />

      <main className="rc-login-container">
        <div className="rc-login-brand">
          <RecruliaMark />
          <span className="rc-login-brand__name">Recrulia</span>
        </div>

        <section className="rc-login-card" aria-labelledby="login-heading">
          <h1 id="login-heading" className="rc-login-card__title">
            Connexion
          </h1>

          <form className="rc-login-form" onSubmit={handleSubmit} noValidate>
            <div className="rc-login-field rc-login-stagger-1">
              <label htmlFor="login-email" className="rc-login-label">
                Adresse e-mail
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                placeholder="prenom@entreprise.com"
                className={`rc-login-input ${fieldErrors.email ? 'rc-login-input--error' : ''}`.trim()}
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (fieldErrors.email) {
                    setFieldErrors((prev) => ({ ...prev, email: '' }));
                  }
                  if (authError) setAuthError('');
                }}
                required
              />
              {fieldErrors.email ? (
                <span className="rc-login-field-error" role="alert">
                  {fieldErrors.email}
                </span>
              ) : null}
            </div>

            <div className="rc-login-field rc-login-stagger-2">
              <label htmlFor="login-password" className="rc-login-label">
                Mot de passe
              </label>
              <div className="rc-login-pw-wrap">
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="••••••••"
                  className={`rc-login-input rc-login-input--pw ${fieldErrors.password ? 'rc-login-input--error' : ''}`.trim()}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (fieldErrors.password) {
                      setFieldErrors((prev) => ({ ...prev, password: '' }));
                    }
                    if (authError) setAuthError('');
                  }}
                  required
                />
                <button
                  type="button"
                  className="rc-login-pw-toggle"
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
              </div>
              {fieldErrors.password ? (
                <span className="rc-login-field-error" role="alert">
                  {fieldErrors.password}
                </span>
              ) : null}
            </div>

            {authError ? (
              <div className="rc-login-alert" role="alert">
                <AlertCircle size={16} aria-hidden="true" />
                <span>{authError}</span>
              </div>
            ) : null}

            <button
              type="submit"
              className="rc-login-submit rc-login-stagger-3"
              disabled={isSubmitting}
            >
              {isSubmitting ? (
                <>
                  <span className="rc-login-spinner" aria-hidden="true" />
                  <span>Connexion en cours…</span>
                </>
              ) : (
                <span>Se connecter</span>
              )}
            </button>

            <div className="rc-login-links rc-login-stagger-4">
              <button
                type="button"
                className="rc-login-forgot"
                onClick={handleForgotPassword}
              >
                Mot de passe oublié ?
              </button>
            </div>
          </form>

          <div className="rc-login-demo rc-login-stagger-4">
            <button
              type="button"
              className="rc-login-demo__toggle"
              aria-expanded={showDemo}
              onClick={() => setShowDemo((prev) => !prev)}
            >
              <span>Accès démonstration (5 espaces internes)</span>
              <ChevronDown
                size={15}
                className={`rc-login-demo__chevron ${showDemo ? 'rc-login-demo__chevron--open' : ''}`.trim()}
                aria-hidden="true"
              />
            </button>

            {showDemo ? (
              <div className="rc-login-demo__list">
                {demoUsers.map((demoUser) => (
                  <button
                    key={demoUser.id}
                    type="button"
                    className="rc-login-demo__btn"
                    onClick={() => handleDemoLogin(demoUser.role)}
                  >
                    <span className="rc-login-demo__role">
                      {tr(ROLE_CONFIG[demoUser.role]?.label ?? demoUser.role)}
                    </span>
                    <span className="rc-login-demo__meta">
                      {demoUser.name} · {demoUser.email}
                    </span>
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        </section>
      </main>
    </div>
  );
}
