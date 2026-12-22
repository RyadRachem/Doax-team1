import { Link } from 'react-router-dom';
import { ArrowRight, Clock, Sparkles } from 'lucide-react';
import { Card } from './Card.jsx';
import { EmptyState } from './EmptyState.jsx';
import { Skeleton } from './Skeleton.jsx';
import { Reveal, TypewriterText } from './Motion.jsx';
import { useI18n } from '../i18n/index.jsx';
import './DashboardWidgets.css';

export function DashboardWelcome({
  firstName,
  roleLabel,
  subtitle,
  actions,
}) {
  const { t, tr } = useI18n();
  return (
    <Reveal>
      <Card className="rc-welcome">
        <div className="rc-welcome__body">
          <div className="rc-welcome__meta">
            <span className="rc-welcome__role-pill">
              <Sparkles size={13} aria-hidden="true" />
              <span>{tr(roleLabel)}</span>
            </span>
            <h2 className="rc-welcome__title">
              {firstName ? t('dashboard.helloName', { name: firstName }) : t('dashboard.hello')}
            </h2>
            <p className="rc-welcome__subtitle">
              <TypewriterText
                text={subtitle}
                speed={30}
                hideCursorOnDone={false}
              />
            </p>
          </div>
          {actions ? <div className="rc-welcome__actions">{actions}</div> : null}
        </div>
      </Card>
    </Reveal>
  );
}

export function KpiCard({
  label,
  value,
  hint,
  icon: Icon,
  accent = 'navy',
  to,
}) {
  const card = (
    <Card className={`rc-kpi-card rc-kpi-card--${accent}${to ? ' rc-kpi-card--link' : ''}`}>
      <div className="rc-kpi-card__top">
        <span className="rc-kpi__label">{label}</span>
        {Icon ? (
          <span className={`rc-kpi-card__icon rc-kpi-card__icon--${accent}`} aria-hidden="true">
            <Icon size={18} />
          </span>
        ) : null}
      </div>
      <div className="rc-kpi__value">{value}</div>
      {hint ? <div className="rc-kpi__hint">{hint}</div> : null}
    </Card>
  );
  // A figure that opens the list it counts (already filtered when the target supports it).
  return to ? <Link to={to} className="rc-kpi-link" aria-label={`${label} : ${value}. Ouvrir la liste`}>{card}</Link> : card;
}

export function PipelineDistributionCard({
  title,
  subtitle,
  segments = [],
  total = 0,
}) {
  const { t } = useI18n();
  return (
    <Card>
      <div className="rc-widget-head">
        <div>
          <h3>{title}</h3>
          {subtitle ? <p className="rc-muted">{subtitle}</p> : null}
        </div>
        <span className="rc-pill">{t('common.total', { count: total })}</span>
      </div>

      {segments.length === 0 || total === 0 ? (
        <EmptyState
          title={t('common.noData')}
          description={t('common.noDataHint')}
          markSize={32}
        />
      ) : (
        <div className="rc-dist-list">
          {segments.map((seg) => {
            const pct = total > 0 ? Math.round((seg.count / total) * 100) : 0;
            return (
              <div key={seg.key} className="rc-dist-item">
                <div className="rc-dist-item__row">
                  <span className="rc-dist-item__label">{seg.label}</span>
                  <span className="rc-dist-item__value">
                    <strong>{seg.count}</strong> ({pct}%)
                  </span>
                </div>
                <div className="rc-dist-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                  <div
                    className={`rc-dist-bar__fill rc-dist-bar__fill--${seg.tone || 'navy'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}

export function PendingActionsCard({
  title,
  items = [],
  emptyTitle,
  emptyDescription,
}) {
  const { t } = useI18n();
  return (
    <Card>
      <div className="rc-widget-head">
        <h3>{title || t('dashboard.priorityActions')}</h3>
        <span className="rc-pill">{items.length}</span>
      </div>

      {items.length === 0 ? (
        <EmptyState
          title={emptyTitle || t('common.noUrgentActions')}
          description={emptyDescription || t('common.noUrgentActionsHint')}
          markSize={32}
        />
      ) : (
        <ul className="rc-pending-list">
          {items.map((item) => (
            <li key={item.id} className="rc-pending-item">
              <div className="rc-pending-item__body">
                <div className="rc-pending-item__title">{item.title}</div>
                {item.meta ? <div className="rc-pending-item__meta">{item.meta}</div> : null}
              </div>
              {item.to ? (
                <Link to={item.to} className="rc-pending-item__link">
                  <span>{item.actionLabel || t('common.treat')}</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function ActivityFeedCard({
  title,
  events = [],
  limit = 5,
}) {
  const { t } = useI18n();
  const visibleEvents = events.slice(0, limit);

  return (
    <Card>
      <div className="rc-widget-head">
        <h3>{title || t('dashboard.recentActivity')}</h3>
        <span className="rc-muted">{t('common.latestCount', { count: visibleEvents.length })}</span>
      </div>

      {visibleEvents.length === 0 ? (
        <EmptyState
          title={t('common.noRecentActivity')}
          description={t('common.noRecentActivityHint')}
          markSize={32}
        />
      ) : (
        <ul className="rc-activity-list">
          {visibleEvents.map((ev) => (
            <li key={ev.id} className="rc-activity-item">
              <span className="rc-activity-item__dot" aria-hidden="true" />
              <div className="rc-activity-item__content">
                <div className="rc-activity-item__text">
                  <strong>{ev.actor}</strong> — {ev.action}
                </div>
                <div className="rc-activity-item__meta">
                  <span className="rc-activity-item__time">
                    <Clock size={12} aria-hidden="true" />
                    {ev.date}
                  </span>
                  {ev.recruitmentId && ev.recruitmentId !== 'Général' ? (
                    <Link to={`/recrutements/${ev.recruitmentId}`} className="rc-link">
                      {ev.recruitmentId}
                    </Link>
                  ) : null}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function DashboardSkeleton() {
  return (
    <div className="rc-page" aria-busy="true" aria-label="Chargement du tableau de bord">
      <Card>
        <Skeleton width="35%" height={24} />
        <div style={{ marginTop: 10 }}>
          <Skeleton width="60%" height={16} />
        </div>
      </Card>
      <div className="rc-kpi-grid">
        {[1, 2, 3, 4].map((n) => (
          <Card key={n}>
            <Skeleton width="55%" height={14} />
            <div style={{ marginTop: 12 }}>
              <Skeleton width="40%" height={30} />
            </div>
          </Card>
        ))}
      </div>
      <div className="rc-dash-grid">
        <Card>
          <Skeleton width="40%" height={20} />
          <div style={{ marginTop: 16 }}>
            <Skeleton width="100%" height={160} />
          </div>
        </Card>
        <Card>
          <Skeleton width="50%" height={20} />
          <div style={{ marginTop: 16 }}>
            <Skeleton width="100%" height={160} />
          </div>
        </Card>
      </div>
    </div>
  );
}
