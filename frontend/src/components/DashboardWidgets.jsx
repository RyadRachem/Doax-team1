import { Link } from 'react-router-dom';
import { ArrowRight, Clock, Sparkles } from 'lucide-react';
import { Card } from './Card.jsx';
import { EmptyState } from './EmptyState.jsx';
import { Skeleton } from './Skeleton.jsx';
import './DashboardWidgets.css';

export function DashboardWelcome({
  firstName,
  roleLabel,
  subtitle,
  actions,
}) {
  return (
    <Card className="rc-welcome">
      <div className="rc-welcome__body">
        <div className="rc-welcome__meta">
          <span className="rc-welcome__role-pill">
            <Sparkles size={13} aria-hidden="true" />
            <span>{roleLabel}</span>
          </span>
          <h2 className="rc-welcome__title">
            Bonjour{firstName ? `, ${firstName}` : ''}
          </h2>
          <p className="rc-welcome__subtitle">{subtitle}</p>
        </div>
        {actions ? <div className="rc-welcome__actions">{actions}</div> : null}
      </div>
    </Card>
  );
}

export function KpiCard({
  label,
  value,
  hint,
  icon: Icon,
  accent = 'navy',
}) {
  return (
    <Card className={`rc-kpi-card rc-kpi-card--${accent}`}>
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
}

export function PipelineDistributionCard({
  title,
  subtitle,
  segments = [],
  total = 0,
}) {
  return (
    <Card>
      <div className="rc-widget-head">
        <div>
          <h3>{title}</h3>
          {subtitle ? <p className="rc-muted">{subtitle}</p> : null}
        </div>
        <span className="rc-pill">{total} total</span>
      </div>

      {segments.length === 0 || total === 0 ? (
        <EmptyState
          title="Aucune donnée disponible"
          description="Les indicateurs apparaîtront dès qu'un dossier sera actif."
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
  title = 'Actions en attente',
  items = [],
  emptyTitle = 'Aucune action urgente',
  emptyDescription = 'Tous vos dossiers prioritaires sont à jour.',
}) {
  return (
    <Card>
      <div className="rc-widget-head">
        <h3>{title}</h3>
        <span className="rc-pill">{items.length}</span>
      </div>

      {items.length === 0 ? (
        <EmptyState
          title={emptyTitle}
          description={emptyDescription}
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
                  <span>{item.actionLabel || 'Traiter'}</span>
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
  title = 'Activité récente',
  events = [],
  limit = 5,
}) {
  const visibleEvents = events.slice(0, limit);

  return (
    <Card>
      <div className="rc-widget-head">
        <h3>{title}</h3>
        <span className="rc-muted">{visibleEvents.length} dernières</span>
      </div>

      {visibleEvents.length === 0 ? (
        <EmptyState
          title="Aucune activité récente"
          description="L'historique des actions apparaîtra ici."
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
