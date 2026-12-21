import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  Sparkles,
  CheckCheck,
  ChevronRight,
  Search,
  User,
  LogOut,
  ChevronDown,
  FileText,
  Compass,
} from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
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
import { Avatar } from '../components/Avatar.jsx';
import './Header.css';

export function Header({ isAiOpen, onToggleAi, pageTitleOverride }) {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const { recruitments } = useRecruitmentStore();

  const [notifications, setNotifications] = useState([]);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);

  const notifRef = useRef(null);
  const userMenuRef = useRef(null);
  const searchRef = useRef(null);

  const roleMeta = getRoleMeta(user?.role);
  const navItems = getNavItemsForRole(user?.role);
  const landingPath = getLandingPathForRole(user?.role);
  const title = pageTitleOverride || getPageTitleForPath(user?.role, location.pathname);
  const isDetailPage = location.pathname.startsWith('/recrutements/');
  const activeNavItem = navItems.find((item) => item.path === location.pathname);
  const breadcrumbSection = isDetailPage
    ? 'Recrutements'
    : activeNavItem?.section || roleMeta?.label || 'Espace';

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
    if (!isNotifOpen && !isUserMenuOpen && !isSearchOpen) return undefined;

    function handleClickOutside(event) {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setIsNotifOpen(false);
      }
      if (userMenuRef.current && !userMenuRef.current.contains(event.target)) {
        setIsUserMenuOpen(false);
      }
      if (searchRef.current && !searchRef.current.contains(event.target)) {
        setIsSearchOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsNotifOpen(false);
        setIsUserMenuOpen(false);
        setIsSearchOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isNotifOpen, isUserMenuOpen, isSearchOpen]);

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    const matchingRoutes = navItems
      .filter((item) => item.label.toLowerCase().includes(q))
      .slice(0, 3)
      .map((item) => ({
        id: `route-${item.path}`,
        kind: 'Page',
        title: item.label,
        subtitle: item.section || roleMeta?.label,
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
        kind: 'Dossier',
        title: `${r.id} — ${r.title}`,
        subtitle: `Étape ${r.currentStep}/9 · ${r.currentActor}`,
        path: `/recrutements/${r.id}`,
      }));
    return [...matchingRecs, ...matchingRoutes];
  }, [searchQuery, navItems, recruitments, roleMeta]);

  async function handleHeaderLogout() {
    setIsUserMenuOpen(false);
    await logout();
    navigate('/login', { replace: true });
  }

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
        <nav aria-label="Fil d'Ariane" className="rc-header__breadcrumb">
          <Link to={landingPath} className="rc-header__crumb-link">
            Accueil
          </Link>
          <ChevronRight size={14} aria-hidden="true" />
          {breadcrumbSection && breadcrumbSection !== title ? (
            <>
              <span className="rc-header__crumb-section">{breadcrumbSection}</span>
              <ChevronRight size={14} aria-hidden="true" />
            </>
          ) : null}
          <h1 className="rc-header__title">{title}</h1>
        </nav>
      </div>

      <div className="rc-header__actions">
        <div className="rc-header__search-wrap" ref={searchRef}>
          <form onSubmit={handleSearchSubmit} className="rc-header__search-form">
            <Search size={16} className="rc-header__search-icon" aria-hidden="true" />
            <input
              type="search"
              className="rc-header__search-input"
              placeholder="Rechercher un dossier ou une page…"
              aria-label="Rechercher un dossier ou une page"
              value={searchQuery}
              onFocus={() => setIsSearchOpen(true)}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setIsSearchOpen(true);
              }}
            />
          </form>

          {isSearchOpen && searchQuery.trim() ? (
            <div className="rc-header__search-dropdown" role="listbox" aria-label="Résultats de recherche">
              {searchResults.length === 0 ? (
                <p className="rc-header__search-empty">Aucun résultat pour « {searchQuery} ».</p>
              ) : (
                searchResults.map((res) => (
                  <button
                    key={res.id}
                    type="button"
                    className="rc-header__search-item"
                    onClick={() => handleSelectSearchResult(res.path)}
                  >
                    <span className="rc-header__search-item-icon" aria-hidden="true">
                      {res.kind === 'Dossier' ? <FileText size={15} /> : <Compass size={15} />}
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

        {roleMeta?.hasAiPanel ? (
          <button
            type="button"
            className={`rc-header__ai-btn ${isAiOpen ? 'rc-header__ai-btn--active' : ''}`.trim()}
            onClick={onToggleAi}
            aria-expanded={isAiOpen}
            aria-controls="rc-ai-panel"
          >
            <Sparkles size={18} aria-hidden="true" />
            <span className="rc-header__ai-label">Assistant IA</span>
          </button>
        ) : null}

        <div className="rc-header__notif-wrap" ref={notifRef}>
          <button
            type="button"
            className="rc-header__bell-btn"
            onClick={() => setIsNotifOpen((prev) => !prev)}
            aria-expanded={isNotifOpen}
            aria-haspopup="true"
            aria-label={
              unreadCount > 0
                ? `Notifications (${unreadCount} non lues)`
                : 'Notifications'
            }
          >
            <Bell size={20} aria-hidden="true" />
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
              aria-label="Liste des notifications"
            >
              <div className="rc-header__notif-head">
                <span className="rc-label">Notifications</span>
                {unreadCount > 0 ? (
                  <button
                    type="button"
                    className="rc-header__mark-all"
                    onClick={handleMarkAllRead}
                  >
                    <CheckCheck size={14} aria-hidden="true" />
                    <span>Tout marquer comme lu</span>
                  </button>
                ) : null}
              </div>

              {notifications.length === 0 ? (
                <p className="rc-header__notif-empty">Aucune notification.</p>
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

        <div className="rc-header__user-wrap" ref={userMenuRef}>
          <button
            type="button"
            className="rc-header__user-btn"
            onClick={() => setIsUserMenuOpen((prev) => !prev)}
            aria-expanded={isUserMenuOpen}
            aria-haspopup="menu"
            aria-label="Menu utilisateur"
          >
            <Avatar initials={user?.initials} tone="navy" size="sm" />
            <span className="rc-header__user-meta">
              <span className="rc-header__user-name">{user?.firstName || user?.name}</span>
              <span className="rc-header__user-role">{roleMeta?.label}</span>
            </span>
            <ChevronDown size={15} className="rc-header__user-chevron" aria-hidden="true" />
          </button>

          {isUserMenuOpen ? (
            <div className="rc-header__user-dropdown" role="menu" aria-label="Menu du profil">
              <div className="rc-header__user-summary">
                <strong>{user?.name}</strong>
                <span>{user?.email}</span>
              </div>
              <button
                type="button"
                role="menuitem"
                className="rc-header__user-item"
                onClick={() => {
                  setIsUserMenuOpen(false);
                  navigate('/profil');
                }}
              >
                <User size={15} aria-hidden="true" />
                <span>Mon profil</span>
              </button>
              <button
                type="button"
                role="menuitem"
                className="rc-header__user-item rc-header__user-item--logout"
                onClick={handleHeaderLogout}
              >
                <LogOut size={15} aria-hidden="true" />
                <span>Se déconnecter</span>
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
