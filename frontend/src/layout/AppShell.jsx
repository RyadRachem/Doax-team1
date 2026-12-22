import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Menu } from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import { demo } from '../services/agentApi.js';
import { getRoleMeta } from '../config/navConfig.js';
import { RecruliaMark } from '../components/RecruliaMark.jsx';
import { WorkspaceWatermark } from '../components/WorkspaceWatermark.jsx';
import { Avatar } from '../components/Avatar.jsx';
import { Sidebar } from './Sidebar.jsx';
import { Header } from './Header.jsx';
import { AiPanel } from './AiPanel.jsx';
import { useToast } from '../components/useToast.js';
import { getLiveStatus, reloadLive, subscribeLiveStatus } from '../services/live/data.js';
import './AppShell.css';

const SIDEBAR_COLLAPSE_KEY = 'recrutia_sidebar_collapsed';
const EASE_OUT_EXPO = 'cubic-bezier(0.22, 1, 0.36, 1)';
const ENTRANCE_DURATION_MS = 700;
const ENTRANCE_STAGGER_MS = 100;

function readCollapsedState() {
  try {
    return window.localStorage.getItem(SIDEBAR_COLLAPSE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function AppShell() {
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const roleMeta = getRoleMeta(user?.role);

  const shellRef = useRef(null);
  const hasPlayedLoginEntranceRef = useRef(false);
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(() => readCollapsedState());
  const [isAiOpen, setIsAiOpen] = useState(false);
  const { showToast } = useToast();

  // Live mode: backend refusals become error toasts; an action executed by the assistant reloads the pages' data.
  useEffect(() => {
    if (demo) return undefined;
    const onError = (event) => showToast({ message: event.detail || 'Le backend a refusé l’action.', tone: 'error' });
    const onExecuted = () => { reloadLive().catch(() => {}); };
    window.addEventListener('doxa:live-error', onError);
    window.addEventListener('doxa:action-executed', onExecuted);
    return () => {
      window.removeEventListener('doxa:live-error', onError);
      window.removeEventListener('doxa:action-executed', onExecuted);
    };
  }, [showToast]);

  // Live mode: other users act on the same requests, so refresh on each page change, when the
  // window regains focus, and every 30 s while the tab is visible.
  const firstPathRef = useRef(true);
  useEffect(() => {
    if (demo) return;
    if (firstPathRef.current) { firstPathRef.current = false; return; }
    reloadLive().catch(() => {});
  }, [location.pathname]);
  useEffect(() => {
    if (demo) return undefined;
    const refresh = () => { if (document.visibilityState === 'visible') reloadLive().catch(() => {}); };
    const timer = window.setInterval(refresh, 30000);
    window.addEventListener('focus', refresh);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', refresh); };
  }, []);

  useLayoutEffect(() => {
    const shouldAnimate =
      Boolean(location.state?.fromLoginTransition) && !hasPlayedLoginEntranceRef.current;

    if (!shouldAnimate || !shellRef.current) {
      return undefined;
    }

    hasPlayedLoginEntranceRef.current = true;

    // Clear route state silently so refreshing doesn't replay the login transition
    try {
      const currentState = window.history.state;
      if (currentState?.usr?.fromLoginTransition) {
        const nextUsr = { ...currentState.usr };
        delete nextUsr.fromLoginTransition;
        window.history.replaceState({ ...currentState, usr: nextUsr }, '');
      }
    } catch {
      // Ignore history errors
    }

    const shell = shellRef.current;
    const anims = [];

    const run = (el, keyframes, delay = 0, duration = ENTRANCE_DURATION_MS) => {
      if (!el || typeof el.animate !== 'function') return;
      anims.push(
        el.animate(keyframes, {
          duration,
          delay,
          easing: EASE_OUT_EXPO,
          fill: 'both',
        }),
      );
    };

    // Subtle overall shell fade-in so there is never an abrupt flash
    run(
      shell,
      [{ opacity: 0 }, { opacity: 1 }],
      0,
      ENTRANCE_DURATION_MS,
    );

    // 1. Sidebar
    const sidebar = shell.querySelector('.rc-sidebar');
    run(
      sidebar,
      [
        { opacity: 0, transform: 'translate3d(-18px, 0, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      0,
    );

    // 2. Header / Navbar (and mobile bar on narrow viewports)
    const header = shell.querySelector('.rc-header');
    run(
      header,
      [
        { opacity: 0, transform: 'translate3d(0, -14px, 0) scale(0.985)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
      ],
      ENTRANCE_STAGGER_MS,
    );

    const mobileBar = shell.querySelector('.rc-shell__mobile-bar');
    run(
      mobileBar,
      [
        { opacity: 0, transform: 'translate3d(0, -12px, 0)' },
        { opacity: 1, transform: 'translate3d(0, 0, 0)' },
      ],
      ENTRANCE_STAGGER_MS,
    );

    // 3. Dashboard welcome section, 4. Statistics cards, 5. Main dashboard content
    const pageContainer = shell.querySelector('.rc-shell__content > .rc-page');
    const contentSections = pageContainer
      ? Array.from(pageContainer.children)
      : Array.from(shell.querySelectorAll('.rc-shell__content > *'));

    contentSections.slice(0, 5).forEach((section, index) => {
      const delay = ENTRANCE_STAGGER_MS * (2 + index);
      run(
        section,
        [
          { opacity: 0, transform: 'translate3d(0, 22px, 0) scale(0.97)' },
          { opacity: 1, transform: 'translate3d(0, 0, 0) scale(1)' },
        ],
        delay,
      );
    });

    return () => {
      anims.forEach((anim) => anim.cancel());
    };
  }, [location.state]);

  function handleToggleSidebarCollapse() {
    setIsSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_COLLAPSE_KEY, String(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  }

  // Ferme le panneau IA si le rôle actif ne dispose pas d'assistant IA
  const canUseAi = Boolean(roleMeta?.hasAiPanel);
  const effectiveAiOpen = canUseAi && isAiOpen;

  useEffect(() => {
    if (!isMobileNavOpen) return undefined;
    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsMobileNavOpen(false);
      }
    }
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [isMobileNavOpen]);

  return (
    <div ref={shellRef} className="rc-shell">
      <Sidebar
        isMobileOpen={isMobileNavOpen}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={handleToggleSidebarCollapse}
        onCloseMobile={() => setIsMobileNavOpen(false)}
      />

      <div className="rc-shell__main-column">
        <div className="rc-shell__mobile-bar rc-on-navy" data-surface="navy">
          <button
            type="button"
            className="rc-shell__menu-btn"
            onClick={() => setIsMobileNavOpen(true)}
            aria-label="Ouvrir le menu de navigation"
          >
            <Menu size={22} aria-hidden="true" />
          </button>

          <div className="rc-shell__mobile-brand">
            <RecruliaMark size={24} />
            <span className="rc-shell__mobile-wordmark">Recrulia</span>
          </div>

          <button
            type="button"
            className="rc-shell__mobile-avatar-btn"
            onClick={() => navigate('/profil')}
            aria-label="Accéder au profil"
          >
            <Avatar initials={user?.initials} tone="cream" size="sm" />
          </button>
        </div>

        <Header
          isAiOpen={effectiveAiOpen}
          onToggleAi={() => setIsAiOpen((prev) => !prev)}
        />

        <main className="rc-shell__workspace">
          <WorkspaceWatermark />
          <div className="rc-shell__content">
            {!demo ? <LiveStatusBanner /> : null}
            <Outlet />
          </div>
        </main>
      </div>

      <AiPanel
        isOpen={effectiveAiOpen}
        onToggle={() => setIsAiOpen((prev) => !prev)}
        onClose={() => setIsAiOpen(false)}
      />
    </div>
  );
}

/** Live mode: a failed load is an error with a retry, never silently empty data. */
function LiveStatusBanner() {
  const status = useSyncExternalStore(subscribeLiveStatus, getLiveStatus, getLiveStatus);
  if (!status.error) return null;
  return (
    <div role="alert" className="rc-alert rc-alert--warning" style={{ marginBottom: 'var(--space-4)', alignItems: 'center' }}>
      <span style={{ flex: 1 }}>
        Impossible de charger les données à jour : {status.error}
        {status.loadedAt ? ' Les informations affichées peuvent être anciennes.' : ''}
      </span>
      <button type="button" className="rc-btn rc-btn--secondary rc-btn--sm" disabled={status.loading}
        onClick={() => reloadLive().catch(() => {})}>
        {status.loading ? 'Chargement…' : 'Réessayer'}
      </button>
    </div>
  );
}
