import { useEffect, useRef, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { ChevronUp, LogOut, User, RefreshCw, X, Check, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { useAuth } from '../auth/useAuth.js';
import {
  ROLE_CONFIG,
  getLandingPathForRole,
  getNavItemsForRole,
  getRoleMeta,
} from '../config/navConfig.js';
import { getDemoUsers } from '../data/mockUsers.js';
import { CirclesMark } from '../components/CirclesMark.jsx';
import { Avatar } from '../components/Avatar.jsx';
import { useToast } from '../components/useToast.js';
import './Sidebar.css';

// Application de démonstration interne : les 5 comptes métier sont toujours accessibles.
const IS_DEMO_MODE = true;
const DEMO_USERS = getDemoUsers();

export function Sidebar({ isMobileOpen, isCollapsed = false, onToggleCollapse, onCloseMobile }) {
  const { user, logout, switchDemoRole } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isRolePickerOpen, setIsRolePickerOpen] = useState(false);
  const accountRef = useRef(null);

  const roleMeta = getRoleMeta(user?.role);
  const navItems = getNavItemsForRole(user?.role);

  // Group nav items by section while preserving order
  const navSections = navItems.reduce((groups, item) => {
    const sectionName = item.section || 'Navigation';
    const existing = groups.find((g) => g.title === sectionName);
    if (existing) {
      existing.items.push(item);
    } else {
      groups.push({ title: sectionName, items: [item] });
    }
    return groups;
  }, []);

  useEffect(() => {
    if (!isMenuOpen) return undefined;

    function handleClickOutside(event) {
      if (accountRef.current && !accountRef.current.contains(event.target)) {
        setIsMenuOpen(false);
        setIsRolePickerOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') {
        setIsMenuOpen(false);
        setIsRolePickerOpen(false);
      }
    }

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isMenuOpen]);

  async function handleLogout() {
    setIsMenuOpen(false);
    onCloseMobile();
    await logout();
    navigate('/login', { replace: true });
  }

  function handleOpenProfile() {
    setIsMenuOpen(false);
    onCloseMobile();
    navigate('/profil');
  }

  function handleSwitchRole(roleKey) {
    const nextUser = switchDemoRole(roleKey);
    setIsMenuOpen(false);
    setIsRolePickerOpen(false);
    onCloseMobile();
    if (nextUser) {
      const targetMeta = ROLE_CONFIG[nextUser.role];
      showToast({
        tone: 'info',
        message: `Connecté en tant que ${nextUser.name} (${targetMeta?.label ?? nextUser.role}).`,
      });
      navigate(getLandingPathForRole(nextUser.role), { replace: true });
    }
  }

  return (
    <>
      {isMobileOpen ? (
        <div
          className="rc-sidebar-backdrop"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      ) : null}

      <aside
        className={`rc-sidebar rc-on-navy ${isCollapsed ? 'rc-sidebar--collapsed' : ''} ${
          isMobileOpen ? 'rc-sidebar--mobile-open' : ''
        }`.trim()}
        data-surface="navy"
        aria-label="Navigation principale"
      >
        <div className="rc-sidebar__top">
          <div className="rc-sidebar__brand">
            <CirclesMark size={28} decorative={false} label="Recrutia" />
            <span className="rc-sidebar__wordmark">Recrutia</span>
          </div>

          {onToggleCollapse ? (
            <button
              type="button"
              className="rc-sidebar__collapse-btn"
              onClick={onToggleCollapse}
              aria-label={isCollapsed ? 'Déplier la barre latérale' : 'Réduire la barre latérale'}
              title={isCollapsed ? 'Déplier le menu' : 'Réduire le menu'}
            >
              {isCollapsed ? (
                <PanelLeftOpen size={18} aria-hidden="true" />
              ) : (
                <PanelLeftClose size={18} aria-hidden="true" />
              )}
            </button>
          ) : null}

          <button
            type="button"
            className="rc-sidebar__mobile-close"
            onClick={onCloseMobile}
            aria-label="Fermer le menu"
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>

        <nav className="rc-sidebar__nav">
          {navSections.map((group) => (
            <div key={group.title} className="rc-sidebar__section">
              <div className="rc-sidebar__section-title">{group.title}</div>
              <ul className="rc-sidebar__list">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.path} className="rc-sidebar__item">
                      <NavLink
                        to={item.path}
                        onClick={onCloseMobile}
                        title={item.label}
                        className={({ isActive }) =>
                          `rc-sidebar__link ${isActive ? 'rc-sidebar__link--active' : ''}`.trim()
                        }
                      >
                        <Icon size={20} strokeWidth={2} className="rc-sidebar__icon" aria-hidden="true" />
                        <span className="rc-sidebar__label">{item.label}</span>
                        <span className="rc-sidebar__tooltip" role="tooltip">
                          {item.label}
                        </span>
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="rc-sidebar__account" ref={accountRef}>
          {isMenuOpen ? (
            <div className="rc-sidebar__menu" role="menu" aria-label="Menu du compte">
              <button
                type="button"
                role="menuitem"
                className="rc-sidebar__menu-item"
                onClick={handleOpenProfile}
              >
                <User size={16} aria-hidden="true" />
                <span>Profil</span>
              </button>

              {IS_DEMO_MODE ? (
                <div className="rc-sidebar__demo-section">
                  <button
                    type="button"
                    role="menuitem"
                    className="rc-sidebar__menu-item"
                    aria-expanded={isRolePickerOpen}
                    onClick={() => setIsRolePickerOpen((prev) => !prev)}
                  >
                    <RefreshCw size={16} aria-hidden="true" />
                    <span>Changer de rôle (démo)</span>
                  </button>

                  {isRolePickerOpen ? (
                    <div className="rc-sidebar__role-list">
                      {DEMO_USERS.map((demoUser) => {
                        const demoRoleLabel = ROLE_CONFIG[demoUser.role]?.label ?? demoUser.role;
                        const isCurrent = demoUser.role === user?.role;
                        return (
                          <button
                            key={demoUser.id}
                            type="button"
                            className={`rc-sidebar__role-option ${
                              isCurrent ? 'rc-sidebar__role-option--current' : ''
                            }`.trim()}
                            onClick={() => handleSwitchRole(demoUser.role)}
                          >
                            <span className="rc-sidebar__role-option-text">
                              <strong>{demoRoleLabel}</strong>
                              <span>{demoUser.name}</span>
                            </span>
                            {isCurrent ? <Check size={14} aria-hidden="true" /> : null}
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              ) : null}

              <button
                type="button"
                role="menuitem"
                className="rc-sidebar__menu-item rc-sidebar__menu-item--logout"
                onClick={handleLogout}
              >
                <LogOut size={16} aria-hidden="true" />
                <span>Déconnexion</span>
              </button>
            </div>
          ) : null}

          <button
            type="button"
            className="rc-sidebar__account-trigger"
            onClick={() => setIsMenuOpen((prev) => !prev)}
            aria-expanded={isMenuOpen}
            aria-haspopup="menu"
            title={`${user?.name ?? ''} — ${roleMeta?.label ?? ''}`}
          >
            <Avatar initials={user?.initials} tone="cream" size="md" />
            <span className="rc-sidebar__account-info">
              <span className="rc-sidebar__account-name">{user?.name}</span>
              <span className="rc-sidebar__account-role">{roleMeta?.label}</span>
            </span>
            <ChevronUp
              size={18}
              className={`rc-sidebar__account-chevron ${
                isMenuOpen ? 'rc-sidebar__account-chevron--open' : ''
              }`.trim()}
              aria-hidden="true"
            />
          </button>
        </div>
      </aside>
    </>
  );
}
