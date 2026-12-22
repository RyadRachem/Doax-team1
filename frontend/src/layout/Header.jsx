import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Bell, CheckCheck, ChevronRight, Globe, Check } from 'lucide-react';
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
import './Header.css';

export function Header({ pageTitleOverride }) {
  const { user } = useAuth();
  const { lang, setLang, t, tr } = useI18n();
  const location = useLocation();
  const navigate = useNavigate();

  const [notifications, setNotifications] = useState([]);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [isLangOpen, setIsLangOpen] = useState(false);

  const notifRef = useRef(null);
  const langRef = useRef(null);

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
    if (!isNotifOpen && !isLangOpen) return undefined;

    function handleClickOutside(event) {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setIsNotifOpen(false);
      }
      if (langRef.current && !langRef.current.contains(event.target)) {
        setIsLangOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsNotifOpen(false);
        setIsLangOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isNotifOpen, isLangOpen]);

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
            {t('common.home')}
          </Link>
          <ChevronRight size={14} aria-hidden="true" />
          {breadcrumbSection && breadcrumbSection !== title ? (
            <>
              <span className="rc-header__crumb-section">{tr(breadcrumbSection)}</span>
              <ChevronRight size={14} aria-hidden="true" />
            </>
          ) : null}
          <span className="rc-header__crumb-current">{tr(title)}</span>
        </nav>
      </div>

      <div className="rc-header__actions">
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
            <Globe size={15} aria-hidden="true" />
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
                <span>{t('common.french')}</span>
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
                <span>{t('common.english')}</span>
                {lang === 'en' ? <Check size={14} aria-hidden="true" /> : null}
              </button>
            </div>
          ) : null}
        </div>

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
            <Bell size={18} aria-hidden="true" />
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
