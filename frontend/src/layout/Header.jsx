import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Bell, Sparkles, CheckCheck, ChevronRight } from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import {
  getLandingPathForRole,
  getPageTitleForPath,
  getRoleMeta,
} from '../config/navConfig.js';
import {
  fetchNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
} from '../services/api.js';
import './Header.css';

export function Header({ isAiOpen, onToggleAi, pageTitleOverride }) {
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [notifications, setNotifications] = useState([]);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const notifRef = useRef(null);

  const roleMeta = getRoleMeta(user?.role);
  const landingPath = getLandingPathForRole(user?.role);
  const title = pageTitleOverride || getPageTitleForPath(user?.role, location.pathname);
  const isDetailPage = location.pathname.startsWith('/recrutements/');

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
    if (!isNotifOpen) return undefined;

    function handleClickOutside(event) {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setIsNotifOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsNotifOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isNotifOpen]);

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
        {isDetailPage ? (
          <nav aria-label="Fil d'Ariane" className="rc-header__breadcrumb">
            <Link to={landingPath} className="rc-header__crumb-link">
              Accueil
            </Link>
            <ChevronRight size={16} aria-hidden="true" />
            <h1 className="rc-header__title">{title}</h1>
          </nav>
        ) : (
          <h1 className="rc-header__title">{title}</h1>
        )}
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
      </div>
    </header>
  );
}
