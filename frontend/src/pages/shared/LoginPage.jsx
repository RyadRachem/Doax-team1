import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import {
  Eye,
  EyeOff,
  AlertCircle,
  ChevronDown,
  Mail,
  Lock,
  ArrowLeft,
} from 'lucide-react';
import { useAuth } from '../../auth/useAuth.js';
import { ROLE_CONFIG, getLandingPathForRole } from '../../config/navConfig.js';
import { getDemoUsers } from '../../data/mockUsers.js';
import { demo } from '../../services/agentApi.js';
import { useToast } from '../../components/useToast.js';
import { useI18n } from '../../i18n/index.jsx';
import './LoginPage.css';

const TRANSITION_DURATION_MS = 1200;
const LOGIN_EXIT_DURATION_MS = 460;
const EASE_OUT_EXPO = 'cubic-bezier(0.22, 1, 0.36, 1)';

const BG_PARTICLES = [
  { id: 1, left: '8%', top: '16%', size: 2.5, delay: '0s', duration: '15s', tone: 'blue' },
  { id: 2, left: '16%', top: '72%', size: 2, delay: '-4s', duration: '18s', tone: 'white' },
  { id: 3, left: '24%', top: '34%', size: 3, delay: '-7s', duration: '16s', tone: 'orange' },
  { id: 4, left: '34%', top: '84%', size: 2, delay: '-2s', duration: '20s', tone: 'blue' },
  { id: 5, left: '42%', top: '12%', size: 2.5, delay: '-9s', duration: '17s', tone: 'white' },
  { id: 6, left: '58%', top: '18%', size: 2, delay: '-5s', duration: '19s', tone: 'blue' },
  { id: 7, left: '66%', top: '78%', size: 3, delay: '-11s', duration: '16s', tone: 'white' },
  { id: 8, left: '74%', top: '28%', size: 2, delay: '-3s', duration: '21s', tone: 'orange' },
  { id: 9, left: '82%', top: '64%', size: 2.5, delay: '-8s', duration: '15s', tone: 'blue' },
  { id: 10, left: '90%', top: '22%', size: 2, delay: '-6s', duration: '18s', tone: 'white' },
  { id: 11, left: '12%', top: '48%', size: 1.5, delay: '-10s', duration: '22s', tone: 'white' },
  { id: 12, left: '88%', top: '82%', size: 2, delay: '-1s', duration: '17s', tone: 'blue' },
  { id: 13, left: '50%', top: '90%', size: 2, delay: '-12s', duration: '19s', tone: 'orange' },
  { id: 14, left: '29%', top: '18%', size: 1.5, delay: '-14s', duration: '23s', tone: 'white' },
  { id: 15, left: '71%', top: '52%', size: 1.5, delay: '-13s', duration: '20s', tone: 'blue' },
  { id: 16, left: '6%', top: '86%', size: 2, delay: '-3.5s', duration: '19s', tone: 'white' },
];

function RecruliaMark() {
  return (
    <svg
      className="rc-login-mark"
      width="74"
      height="70"
      viewBox="0 0 137 130"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="Recrulia"
    >
      <g clipPath="url(#rc_login_logo_clip)">
        <path
          d="M5.8385 5.55573C9.42237 5.20043 15.958 5.3741 19.7712 5.377C30.2948 5.49688 40.8194 5.51938 51.3433 5.44453C56.1145 5.40064 60.8859 5.4322 65.6561 5.53917C77.3901 5.76026 84.3637 6.3549 95.1323 11.2123C114.173 19.8012 122.938 40.4403 106.126 56.4032C101.823 60.4891 96.9113 63.6033 91.575 66.2604C90.4204 66.8362 89.0377 67.6098 87.8753 68.1116C74.1001 55.1703 46.4954 55.4428 31.9502 67.0379C28.9846 69.402 26.0519 73.2434 23.6418 76.3985C16.1485 86.2083 10.2326 97.7956 6.19805 109.463C6.03284 109.941 5.91901 110.408 5.74886 110.875L5.50465 12.2563C5.46504 10.4563 5.54366 7.25934 5.8385 5.55573Z"
          fill="#96A6DA"
        />
        <path
          d="M5.8385 5.55573C9.42237 5.20043 15.958 5.3741 19.7712 5.377C19.9101 6.05098 19.827 6.20929 20.6522 6.24592C20.4638 6.31743 20.4062 6.33783 20.2769 6.50473L20.222 6.84983C19.7562 7.1074 19.3362 6.93102 19.059 7.09814C17.016 8.32959 14.2217 8.43745 12.251 9.68568C9.96442 11.1339 8.62086 13.5988 6.76668 15.4749C6.74793 15.494 6.51142 15.451 6.47478 15.4433C6.44604 15.6829 6.4136 15.922 6.37749 16.1605C5.91787 15.6906 6.38327 15.7881 5.90885 15.2429L5.78506 15.3916C5.77393 14.7173 5.833 12.7044 5.50465 12.2563C5.46504 10.4563 5.54366 7.25934 5.8385 5.55573Z"
          fill="#B1BFEB"
        />
        <path
          d="M58.7854 26.1698C63.1963 25.8547 67.8922 27.2077 71.2963 30.0562C82.4629 39.4001 75.7538 55.1012 61.8876 56.4017C61.6639 56.4344 61.4392 56.4586 61.2138 56.4743C52.4777 57.1467 43.844 51.2465 43.3485 42.1735C43.1552 38.631 44.4118 34.7884 46.7549 32.1281C49.7991 28.6032 54.1365 26.455 58.7854 26.1698Z"
          fill="#090623"
        />
        <path
          d="M118.118 24.9492C118.813 25.2337 120.192 26.329 120.808 26.8236C124.667 29.9215 127.717 33.9259 129.15 38.7121C130.856 44.4147 129.826 50.9838 126.987 56.1645C119.103 70.2488 103.142 76.5153 88.6748 81.1884C82.1008 83.3131 75.4646 85.2401 68.7751 86.9667C49.2954 92.1483 17.5263 100.05 7.17156 119.079C6.14287 121.092 5.54921 122.442 4.80078 124.554C5.01587 115.517 13.5651 106.152 20.4186 100.906C33.3468 91.0096 48.9436 84.6781 64.3589 79.7401C76.2801 75.9215 88.2397 72.5223 99.4172 66.7162C112.924 59.7167 128.436 45.8638 120.698 29.1395C120.026 27.6871 118.898 26.4245 118.166 25.0424L118.118 24.9492Z"
          fill="#FD861B"
        />
        <path
          d="M102.679 79.4844C103.38 79.5545 114.022 91.5116 115.16 92.7645C120.234 98.3422 125.382 103.852 130.603 109.291C126.345 109.415 121.771 109.339 117.496 109.339L94.6377 109.34C90.9707 109.335 87.2921 109.376 83.6266 109.336C82.3322 108.108 79.5339 104.749 78.3396 103.377C75.78 100.421 73.1601 97.5191 70.4818 94.6712C69.5782 93.6967 67.551 91.411 66.6221 90.6481C75.4571 88.0864 84.5486 86.1171 93.257 83.0548C96.4029 81.9485 99.5547 80.6706 102.679 79.4844Z"
          fill="#697DBD"
        />
      </g>
      <defs>
        <clipPath id="rc_login_logo_clip">
          <rect width="136.411" height="129.818" fill="white" />
        </clipPath>
      </defs>
    </svg>
  );
}

export default function LoginPage() {
  const { user, isAuthenticated, login, switchDemoRole } = useAuth();
  const { tr } = useI18n();
  const demoUsers = getDemoUsers();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [phase, setPhase] = useState('intro');
  const [formAnimKey, setFormAnimKey] = useState(0);
  const [isExiting, setIsExiting] = useState(false);
  const screenRef = useRef(null);
  const introRef = useRef(null);
  const brandRef = useRef(null);
  const cardRef = useRef(null);
  const emailFieldRef = useRef(null);
  const passwordFieldRef = useRef(null);
  const actionsRef = useRef(null);
  const demoRef = useRef(null);
  const brandFlipRef = useRef(null);
  const brandSloganRef = useRef(null);
  const activeAnimationsRef = useRef([]);
  const exitTimerRef = useRef(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [changeRequired, setChangeRequired] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showDemo, setShowDemo] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({ email: '', password: '' });
  const [authError, setAuthError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  useLayoutEffect(() => {
    activeAnimationsRef.current.forEach((anim) => anim.cancel());
    activeAnimationsRef.current = [];

    if (phase !== 'transition') {
      return undefined;
    }

    const anims = [];

    if (introRef.current && typeof introRef.current.animate === 'function') {
      anims.push(
        introRef.current.animate(
          [
            { opacity: 1, transform: 'translate3d(-50%, -18%, 0)' },
            { opacity: 0, transform: 'translate3d(-50%, 12px, 0)' },
          ],
          { duration: 360, easing: 'cubic-bezier(0.4, 0, 0.2, 1)', fill: 'both' },
        ),
      );
    }

    if (brandRef.current && typeof brandRef.current.animate === 'function') {
      const flip = brandFlipRef.current;
      let startTransform = 'translate3d(0, 48px, 0) scale(1.25)';

      if (flip) {
        const endRect = brandRef.current.getBoundingClientRect();
        const prevCenterX = flip.left + flip.width / 2;
        const prevCenterY = flip.top + flip.height / 2;
        const endCenterX = endRect.left + endRect.width / 2;
        const endCenterY = endRect.top + endRect.height / 2;
        const dx = prevCenterX - endCenterX;
        const dy = prevCenterY - endCenterY;
        const scale = endRect.width > 0 ? Math.min(Math.max(flip.width / endRect.width, 0.85), 1.65) : 1.25;
        startTransform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0) scale(${scale.toFixed(3)})`;
      }

      anims.push(
        brandRef.current.animate(
          [
            { transform: startTransform },
            { transform: 'translate3d(0, 0, 0) scale(1)' },
          ],
          { duration: 780, easing: EASE_OUT_EXPO, fill: 'both' },
        ),
      );
    }

    if (brandSloganRef.current && typeof brandSloganRef.current.animate === 'function') {
      anims.push(
        brandSloganRef.current.animate(
          [
            { opacity: 0, transform: 'translate3d(0, 18px, 0)' },
            { opacity: 1, transform: 'translate3d(0, 0, 0)' },
          ],
          { duration: 680, delay: 200, easing: EASE_OUT_EXPO, fill: 'both' },
        ),
      );
    }

    if (cardRef.current && typeof cardRef.current.animate === 'function') {
      anims.push(
        cardRef.current.animate(
          [
            { opacity: 0, transform: 'translate3d(0, 25px, 0) scale(0.97)' },
            { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
          ],
          { duration: 700, delay: 120, easing: EASE_OUT_EXPO, fill: 'both' },
        ),
      );
    }

    const staggered = [
      { el: emailFieldRef.current, delay: 220 },
      { el: passwordFieldRef.current, delay: 320 },
      { el: actionsRef.current, delay: 420 },
      { el: demoRef.current, delay: 520 },
    ];

    staggered.forEach(({ el, delay }) => {
      if (el && typeof el.animate === 'function') {
        anims.push(
          el.animate(
            [
              { opacity: 0, transform: 'translate3d(0, 14px, 0) scale(0.985)' },
              { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
            ],
            { duration: 650, delay, easing: EASE_OUT_EXPO, fill: 'both' },
          ),
        );
      }
    });

    activeAnimationsRef.current = anims;

    return () => {
      anims.forEach((anim) => anim.cancel());
      activeAnimationsRef.current = [];
    };
  }, [phase, formAnimKey]);

  useEffect(() => {
    if (phase === 'transition') {
      const timerId = window.setTimeout(() => {
        setPhase('login');
      }, TRANSITION_DURATION_MS);
      return () => window.clearTimeout(timerId);
    }

    return undefined;
  }, [phase]);

  useEffect(() => {
    return () => {
      if (exitTimerRef.current) {
        window.clearTimeout(exitTimerRef.current);
      }
    };
  }, []);

  if (isAuthenticated && user && !isExiting) {
    return <Navigate to={getLandingPathForRole(user.role)} replace />;
  }

  function transitionToApp(targetPath) {
    setIsExiting(true);

    activeAnimationsRef.current.forEach((anim) => anim.cancel());
    const anims = [];

    if (cardRef.current && typeof cardRef.current.animate === 'function') {
      anims.push(
        cardRef.current.animate(
          [
            { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
            { opacity: 0, transform: 'translate3d(0, 25px, 0) scale(0.97)' },
          ],
          { duration: 700, easing: EASE_OUT_EXPO, fill: 'forwards' },
        ),
      );
    }

    if (brandRef.current && typeof brandRef.current.animate === 'function') {
      anims.push(
        brandRef.current.animate(
          [
            { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
            { opacity: 0, transform: 'translate3d(0, -14px, 0) scale(0.97)' },
          ],
          { duration: 520, easing: EASE_OUT_EXPO, fill: 'forwards' },
        ),
      );
    }

    if (screenRef.current && typeof screenRef.current.animate === 'function') {
      anims.push(
        screenRef.current.animate(
          [{ opacity: 1 }, { opacity: 0 }],
          { duration: 480, delay: 140, easing: EASE_OUT_EXPO, fill: 'forwards' },
        ),
      );
    }

    activeAnimationsRef.current = anims;

    exitTimerRef.current = window.setTimeout(() => {
      navigate(targetPath, {
        replace: true,
        state: { fromLoginTransition: true },
      });
    }, LOGIN_EXIT_DURATION_MS);
  }

  function handleContinue() {
    if (phase === 'intro') {
      if (brandRef.current) {
        brandFlipRef.current = brandRef.current.getBoundingClientRect();
      }
      setFormAnimKey((prev) => prev + 1);
      setPhase('transition');
    }
  }

  function handleReplayIntro() {
    setPhase('intro');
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
      const authenticatedUser = await login({ email, password, newPassword });
      transitionToApp(getLandingPathForRole(authenticatedUser.role));
    } catch (error) {
      if (error.changeRequired) setChangeRequired(true);
      setIsExiting(false);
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
      transitionToApp(getLandingPathForRole(nextUser.role));
    }
  }

  function handleForgotPassword() {
    showToast({
      tone: 'info',
      message: 'Contactez l’équipe RH Doxa pour réinitialiser votre accès.',
    });
  }

  const isIntro = phase === 'intro';
  const isCardVisible = phase !== 'intro';

  return (
    <div ref={screenRef} className={`rc-login-screen rc-login-screen--${phase}`}>
      <div className="rc-login-screen__glow" aria-hidden="true" />
      <div className="rc-login-particles" aria-hidden="true">
        {BG_PARTICLES.map((particle) => (
          <span
            key={particle.id}
            className={`rc-login-particle rc-login-particle--${particle.tone}`}
            style={{
              left: particle.left,
              top: particle.top,
              width: `${particle.size}px`,
              height: `${particle.size}px`,
              animationDelay: particle.delay,
              animationDuration: particle.duration,
            }}
          />
        ))}
      </div>

      <main className={`rc-login-container rc-login-container--${phase}`}>
        <div className={`rc-login-brand-panel rc-login-brand-panel--${phase}`}>
          <div ref={brandRef} className={`rc-login-brand rc-login-brand--${phase}`}>
            <div className="rc-login-mark-stage">
              <span className="rc-login-mark-halo" aria-hidden="true" />
              <svg
                className="rc-login-orbit"
                viewBox="0 0 120 120"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="rcOrbitStreak" x1="12" y1="88" x2="108" y2="34" gradientUnits="userSpaceOnUse">
                    <stop offset="0%" stopColor="#FF8500" stopOpacity="0" />
                    <stop offset="45%" stopColor="#FFD28A" stopOpacity="0.95" />
                    <stop offset="75%" stopColor="#FF8500" stopOpacity="1" />
                    <stop offset="100%" stopColor="#FF8500" stopOpacity="0" />
                  </linearGradient>
                </defs>
                <ellipse
                  className="rc-login-orbit__arc"
                  cx="60"
                  cy="62"
                  rx="46"
                  ry="30"
                  transform="rotate(-24 60 62)"
                  stroke="url(#rcOrbitStreak)"
                  strokeWidth="3.2"
                  strokeLinecap="round"
                />
              </svg>
              <RecruliaMark />
            </div>
            <span className="rc-login-brand__name">Recrulia</span>
          </div>

          <div
            ref={brandSloganRef}
            className={`rc-login-brand-slogan rc-login-brand-slogan--${phase}`}
            aria-hidden={isIntro}
          >
            <h2 className="rc-login-brand-slogan__title">
              Le recrutement, du besoin à la décision.
            </h2>
            <p className="rc-login-brand-slogan__sub">
              Pilotez vos demandes, grilles d’évaluation, présélections et décisions finales depuis un espace unifié.
            </p>
          </div>
        </div>

        <div
          ref={introRef}
          className={`rc-login-intro rc-login-intro--${phase}`}
          aria-hidden={!isIntro}
          inert={!isIntro}
        >
          <p className="rc-login-intro__slogan">
            Le recrutement, du besoin à la décision.
          </p>
          <button
            type="button"
            className="rc-login-intro__cta"
            onClick={handleContinue}
          >
            CONTINUER
          </button>
        </div>

        <div className={`rc-login-form-panel rc-login-form-panel--${phase}`}>
          <section
            ref={cardRef}
            className={`rc-login-card rc-login-card--${phase}`}
            aria-labelledby="login-heading"
            aria-hidden={isIntro}
            inert={isIntro}
          >
          <div className="rc-login-card__header">
            <h1 id="login-heading" className="rc-login-card__title">
              Connexion
            </h1>
            <button
              type="button"
              className="rc-login-back"
              onClick={handleReplayIntro}
              aria-label="Retour à l’écran d’accueil"
            >
              <ArrowLeft size={15} aria-hidden="true" />
              <span>Retour</span>
            </button>
          </div>

          <form
            key={formAnimKey}
            className="rc-login-form"
            onSubmit={handleSubmit}
            noValidate
          >
            <div
              ref={emailFieldRef}
              className={`rc-login-field ${isCardVisible ? '' : 'rc-login-stagger-hidden'}`.trim()}
            >
              <label htmlFor="login-email" className="rc-login-label">
                Adresse e-mail
              </label>
              <div className="rc-login-input-wrap">
                <Mail
                  size={17}
                  className="rc-login-input-icon"
                  aria-hidden="true"
                />
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  placeholder="prenom@entreprise.com"
                  className={`rc-login-input rc-login-input--with-icon ${fieldErrors.email ? 'rc-login-input--error' : ''}`.trim()}
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setChangeRequired(false);
                    setNewPassword('');
                    if (fieldErrors.email) {
                      setFieldErrors((prev) => ({ ...prev, email: '' }));
                    }
                    if (authError) setAuthError('');
                  }}
                  required
                />
              </div>
              {fieldErrors.email ? (
                <span className="rc-login-field-error" role="alert">
                  {fieldErrors.email}
                </span>
              ) : null}
            </div>

            <div
              ref={passwordFieldRef}
              className={`rc-login-field ${isCardVisible ? '' : 'rc-login-stagger-hidden'}`.trim()}
            >
              <label htmlFor="login-password" className="rc-login-label">
                Mot de passe
              </label>
              <div className="rc-login-input-wrap">
                <Lock
                  size={17}
                  className="rc-login-input-icon"
                  aria-hidden="true"
                />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="••••••••"
                  className={`rc-login-input rc-login-input--with-icon rc-login-input--pw ${fieldErrors.password ? 'rc-login-input--error' : ''}`.trim()}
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

            {changeRequired && <label className="rc-login-label">
              Nouveau mot de passe
              <input type="password" autoComplete="new-password" required className="rc-login-input"
                value={newPassword} onChange={event => setNewPassword(event.target.value)} />
            </label>}
            {authError ? (
              <div className="rc-login-alert" role="alert">
                <AlertCircle size={16} aria-hidden="true" />
                <span>{authError}</span>
              </div>
            ) : null}

            <div
              ref={actionsRef}
              className={`rc-login-actions ${isCardVisible ? '' : 'rc-login-stagger-hidden'}`.trim()}
            >
              <button
                type="submit"
                className="rc-login-submit"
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

              <button
                type="button"
                className="rc-login-forgot"
                onClick={handleForgotPassword}
              >
                Mot de passe oublié ?
              </button>
            </div>
          </form>

          <div
            ref={demoRef}
            style={demo ? undefined : {display:'none'}}
            className={`rc-login-demo ${isCardVisible ? '' : 'rc-login-stagger-hidden'}`.trim()}
          >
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
        </div>
      </main>
    </div>
  );
}
