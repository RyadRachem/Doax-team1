import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  Sparkles,
  CheckCheck,
  ChevronRight,
  Search,
  FileText,
  Compass,
  Moon,
  Sun,
  Globe,
  Check,
} from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import { useI18n } from '../i18n/index.jsx';
import {
  getLandingPathForRole,
  getNavItemsForRole,
  getPageTitleForPath,
  getRoleMeta,
} from '../config/navConfig.js';
import {
  fetchNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
} from '../services/api.js';
import { useRecruitmentStore } from '../services/recruitmentService.js';
import './Header.css';

export function Header({ isAiOpen, onToggleAi, pageTitleOverride }) {
  const { user } = useAuth();
  const { lang, setLang, t, tr } = useI18n();
  const location = useLocation();
  const navigate = useNavigate();
  const { recruitments } = useRecruitmentStore();

  const [notifications, setNotifications] = useState([]);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [isLangOpen, setIsLangOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [theme, setTheme] = useState(() => {
    try {
      return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
    } catch {
      return 'light';
    }
  });

  const notifRef = useRef(null);
  const langRef = useRef(null);
  const searchRef = useRef(null);

  const roleMeta = getRoleMeta(user?.role);
  const navItems = getNavItemsForRole(user?.role);
  const landingPath = getLandingPathForRole(user?.role);
  const title = pageTitleOverride || getPageTitleForPath(user?.role, location.pathname);
  const isDetailPage = location.pathname.startsWith('/recrutements/');
  const isRequestsPage = location.pathname === '/mes-demandes';
  const activeNavItem = navItems.find((item) => item.path === location.pathname);
  const breadcrumbSection = isDetailPage
    ? 'Recrutements'
    : activeNavItem?.section || roleMeta?.label || 'Espace';

  function handleToggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try {
      window.localStorage.setItem('recrutia_theme', next);
    } catch {
      // Ignore storage errors
    }
  }

  useEffect(() => {
    let active = true;
    fetchNotifications().then((items) => {
      if (active) setNotifications(items);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!isNotifOpen && !isSearchOpen && !isLangOpen) return undefined;

    function handleClickOutside(event) {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setIsNotifOpen(false);
      }
      if (langRef.current && !langRef.current.contains(event.target)) {
        setIsLangOpen(false);
      }
      if (searchRef.current && !searchRef.current.contains(event.target)) {
        setIsSearchOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsNotifOpen(false);
        setIsLangOpen(false);
        setIsSearchOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isNotifOpen, isSearchOpen, isLangOpen]);

  const searchResults = (() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    const matchingRoutes = navItems
      .filter((item) => {
        const label = tr(item.label).toLowerCase();
        return label.includes(q) || item.label.toLowerCase().includes(q);
      })
      .slice(0, 3)
      .map((item) => ({
        id: `route-${item.path}`,
        kind: t('common.pageKind'),
        title: tr(item.label),
        subtitle: tr(item.section || roleMeta?.label),
        path: item.path,
      }));
    const matchingRecs = recruitments
      .filter(
        (r) =>
          r.id.toLowerCase().includes(q) ||
          r.title.toLowerCase().includes(q) ||
          (r.department || '').toLowerCase().includes(q),
      )
      .slice(0, 4)
      .map((r) => ({
        id: `rec-${r.id}`,
        kind: t('common.dossierKind'),
        title: `${r.id} — ${r.title}`,
        subtitle: `${t('common.stepOf', { step: r.currentStep })} · ${tr(r.currentActor)}`,
        path: `/recrutements/${r.id}`,
      }));
    return [...matchingRecs, ...matchingRoutes];
  })();

  function handleSelectSearchResult(path) {
    setIsSearchOpen(false);
    setSearchQuery('');
    navigate(path);
  }

  function handleSearchSubmit(event) {
    event.preventDefault();
    if (searchResults.length > 0) {
      handleSelectSearchResult(searchResults[0].path);
    }
  }

  const unreadCount = notifications.filter((n) => !n.read).length;

  async function handleNotificationClick(notif) {
    const updated = await markNotificationAsRead(notif.id);
    setNotifications(updated);
    setIsNotifOpen(false);
    if (notif.path) {
      navigate(notif.path);
    }
  }

  async function handleMarkAllRead() {
    const updated = await markAllNotificationsAsRead();
    setNotifications(updated);
  }

  return (
    <header className="rc-header">
      <div className="rc-header__left">
        {isRequestsPage ? (
          <h1 className="rc-header__title rc-header__title--standalone">{tr(title)}</h1>
        ) : (
          <nav aria-label="Fil d'Ariane" className="rc-header__breadcrumb">
            <Link to={landingPath} className="rc-header__crumb-link">
              {t('common.home')}
            </Link>
            <ChevronRight size={14} aria-hidden="true" />
            {breadcrumbSection && breadcrumbSection !== title ? (
              <>
                <span className="rc-header__crumb-section">{tr(breadcrumbSection)}</span>
                <ChevronRight size={14} aria-hidden="true" />
              </>
            ) : null}
            <h1 className="rc-header__title">{tr(title)}</h1>
          </nav>
        )}
      </div>

      <div className="rc-header__center">
        <div className="rc-header__search-wrap" ref={searchRef}>
          <form onSubmit={handleSearchSubmit} className="rc-header__search-form">
            <Search size={16} className="rc-header__search-icon" aria-hidden="true" />
            <input
              type="search"
              className="rc-header__search-input"
              placeholder={t('common.searchPlaceholder')}
              aria-label={t('common.searchAria')}
              value={searchQuery}
              onFocus={() => setIsSearchOpen(true)}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setIsSearchOpen(true);
              }}
            />
          </form>

          {isSearchOpen && searchQuery.trim() ? (
            <div className="rc-header__search-dropdown" role="listbox" aria-label={t('common.searchResultsAria')}>
              {searchResults.length === 0 ? (
                <p className="rc-header__search-empty">{t('common.searchNoResults', { query: searchQuery })}</p>
              ) : (
                searchResults.map((res) => (
                  <button
                    key={res.id}
                    type="button"
                    className="rc-header__search-item"
                    onClick={() => handleSelectSearchResult(res.path)}
                  >
                    <span className="rc-header__search-item-icon" aria-hidden="true">
                      {res.kind === t('common.dossierKind') ? <FileText size={15} /> : <Compass size={15} />}
                    </span>
                    <span className="rc-header__search-item-body">
                      <span className="rc-header__search-item-title">{res.title}</span>
                      <span className="rc-header__search-item-sub">{res.subtitle}</span>
                    </span>
                    <span className="rc-header__search-kind">{res.kind}</span>
                  </button>
                ))
              )}
            </div>
          ) : null}
        </div>
      </div>

      <div className="rc-header__actions">
        {roleMeta?.hasAiPanel ? (
          <button
            type="button"
            className={`rc-header__ai-btn ${isAiOpen ? 'rc-header__ai-btn--active' : ''}`.trim()}
            onClick={onToggleAi}
            aria-expanded={isAiOpen}
            aria-controls="rc-ai-panel"
          >
            <Sparkles size={18} aria-hidden="true" />
            <span className="rc-header__ai-label">{t('common.aiAssistant')}</span>
          </button>
        ) : null}

        <div className="rc-header__lang-wrap" ref={langRef}>
          <button
            type="button"
            className="rc-header__lang-btn"
            onClick={() => setIsLangOpen((prev) => !prev)}
            aria-expanded={isLangOpen}
            aria-haspopup="menu"
            aria-label={t('common.languageAria')}
            title={t('common.language')}
          >
            <Globe size={16} aria-hidden="true" />
            <span>{lang.toUpperCase()}</span>
          </button>

          {isLangOpen ? (
            <div className="rc-header__lang-dropdown" role="menu" aria-label={t('common.language')}>
              <button
                type="button"
                role="menuitem"
                className={`rc-header__lang-option ${lang === 'fr' ? 'rc-header__lang-option--active' : ''}`.trim()}
                onClick={() => {
                  setLang('fr');
                  setIsLangOpen(false);
                }}
              >
                <span>🇫🇷 {t('common.french')}</span>
                {lang === 'fr' ? <Check size={14} aria-hidden="true" /> : null}
              </button>
              <button
                type="button"
                role="menuitem"
                className={`rc-header__lang-option ${lang === 'en' ? 'rc-header__lang-option--active' : ''}`.trim()}
                onClick={() => {
                  setLang('en');
                  setIsLangOpen(false);
                }}
              >
                <span>🇬🇧 {t('common.english')}</span>
                {lang === 'en' ? <Check size={14} aria-hidden="true" /> : null}
              </button>
            </div>
          ) : null}
        </div>

        <button
          type="button"
          className="rc-header__bell-btn"
          onClick={handleToggleTheme}
          aria-pressed={theme === 'dark'}
          aria-label={theme === 'dark' ? t('common.lightMode') : t('common.darkMode')}
          title={theme === 'dark' ? t('common.lightModeTitle') : t('common.darkModeTitle')}
        >
          {theme === 'dark' ? (
            <Sun size={19} aria-hidden="true" />
          ) : (
            <Moon size={19} aria-hidden="true" />
          )}
        </button>

        <div className="rc-header__notif-wrap" ref={notifRef}>
          <button
            type="button"
            className="rc-header__bell-btn"
            onClick={() => setIsNotifOpen((prev) => !prev)}
            aria-expanded={isNotifOpen}
            aria-haspopup="true"
            aria-label={
              unreadCount > 0
                ? t('common.notificationsUnread', { count: unreadCount })
                : t('common.notifications')
            }
          >
            <Bell size={19} aria-hidden="true" />
            {unreadCount > 0 ? (
              <span className="rc-header__badge" aria-hidden="true">
                {unreadCount}
              </span>
            ) : null}
          </button>

          {isNotifOpen ? (
            <div
              className="rc-header__notif-dropdown"
              role="region"
              aria-label={t('common.notifications')}
            >
              <div className="rc-header__notif-head">
                <span className="rc-label">{t('common.notifications')}</span>
                {unreadCount > 0 ? (
                  <button
                    type="button"
                    className="rc-header__mark-all"
                    onClick={handleMarkAllRead}
                  >
                    <CheckCheck size={14} aria-hidden="true" />
                    <span>{t('common.markAllRead')}</span>
                  </button>
                ) : null}
              </div>

              {notifications.length === 0 ? (
                <p className="rc-header__notif-empty">{t('common.noNotifications')}</p>
              ) : (
                <ul className="rc-header__notif-list">
                  {notifications.map((notif) => (
                    <li key={notif.id}>
                      <button
                        type="button"
                        className={`rc-header__notif-item ${
                          !notif.read ? 'rc-header__notif-item--unread' : ''
                        }`.trim()}
                        onClick={() => handleNotificationClick(notif)}
                      >
                        <div className="rc-header__notif-item-top">
                          <span className="rc-header__notif-title">{notif.title}</span>
                          {!notif.read ? (
                            <span className="rc-header__unread-dot" aria-label="Non lue" />
                          ) : null}
                        </div>
                        <p className="rc-header__notif-desc">{notif.description}</p>
                        <span className="rc-header__notif-time">{notif.time}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
