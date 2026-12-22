import { useCallback, useState } from 'react';
import { AlertCircle, CheckCircle2, Info, Sparkles, TriangleAlert } from 'lucide-react';
import {
  APPLICATION_STAGES,
  EVIDENCE_TIERS,
  EVALUATION_STATUSES,
  INTERVIEW_STATUSES,
  RECRUITMENT_STATUSES,
  getStepMeta,
} from '../config/workflow.js';
import { getRejectionCodeLabel } from '../services/recruitmentService.js';
import { StatusBadge } from './StatusBadge.jsx';
import { StepProgressBar } from './StepProgressBar.jsx';
import { useToast } from './useToast.js';
import './WorkspaceUI.css';

/* -------------------------------------------------------------------------- */
/* En-tête de page                                                            */
/* -------------------------------------------------------------------------- */

export function PageHeader({
  title,
  subtitle,
  actions = null,
  badge = null,
  step = null,
  stepStatus = 'progress',
  stepLabel = '',
}) {
  return (
    <header className="rc-page-header">
      <div className="rc-page-header__main">
        <div className="rc-row">
          <h1 className="rc-h1">{title}</h1>
          {badge}
        </div>
        {subtitle ? <p className="rc-page-header__subtitle">{subtitle}</p> : null}
        {step ? (
          <StepProgressBar
            currentStep={step}
            status={stepStatus}
            labelOverride={stepLabel}
            showLabel={!subtitle}
            className="rc-page-header__stepbar"
          />
        ) : null}
      </div>
      {actions ? <div className="rc-page-header__actions">{actions}</div> : null}
    </header>
  );
}

/* -------------------------------------------------------------------------- */
/* Badges métier                                                              */
/* -------------------------------------------------------------------------- */

export function RecStatusBadge({ rec, size = 'md' }) {
  if (!rec) return null;
  const meta = RECRUITMENT_STATUSES[rec.status] || RECRUITMENT_STATUSES.progress;
  return <StatusBadge tone={meta.badge} label={meta.label} size={size} />;
}

export function StageBadge({ stage, size = 'md' }) {
  const meta = APPLICATION_STAGES[stage];
  if (!meta) return <StatusBadge tone="neutral" label={stage || '—'} size={size} />;
  return <StatusBadge tone={meta.badge} label={meta.label} size={size} />;
}

export function InterviewBadge({ status, size = 'md' }) {
  const meta = INTERVIEW_STATUSES[status] || INTERVIEW_STATUSES.proposed;
  return <StatusBadge tone={meta.badge} label={meta.label} size={size} />;
}

export function EvaluationBadge({ ev, size = 'md' }) {
  if (!ev) return null;
  const meta = EVALUATION_STATUSES[ev.status] || EVALUATION_STATUSES.missing;
  return (
    <StatusBadge
      tone={ev.flagged ? 'warning' : meta.badge}
      label={ev.flagged ? 'Version de grille obsolète' : meta.label}
      size={size}
    />
  );
}

export function EvidenceBadge({ level, size = 'md' }) {
  const map = {
    [EVIDENCE_TIERS.PRO]: 'pro',
    [EVIDENCE_TIERS.ACADEMIC]: 'academic',
    [EVIDENCE_TIERS.TRAINING]: 'training',
    [EVIDENCE_TIERS.MENTIONED]: 'mentioned',
    [EVIDENCE_TIERS.NONE]: 'none',
  };
  const key = map[level] || 'none';
  return (
    <span className={`rc-ev-evidence rc-ev-evidence--${key} rc-ev-evidence--${size}`} data-level={key}>
      {level || EVIDENCE_TIERS.NONE}
    </span>
  );
}

function rejectionLabel(code) {
  return code ? getRejectionCodeLabel(code) : '—';
}
void rejectionLabel;

/* -------------------------------------------------------------------------- */
/* Exécution d'action avec toast + état occupé                                */
/* -------------------------------------------------------------------------- */

function useActionRunner() {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(null);

  const run = useCallback(
    async (key, fn, okMessage) => {
      setBusy(key);
      try {
        const result = await fn();
        const message = typeof okMessage === 'function' ? okMessage(result) : okMessage;
        if (message) showToast({ tone: 'success', message });
        return { ok: true, result };
      } catch (error) {
        const message =
          error instanceof Error && error.message
            ? error.message
            : 'Action impossible : vérifiez le rôle et l’étape en cours.';
        showToast({ tone: 'error', message });
        return { ok: false, error: message };
      } finally {
        setBusy(null);
      }
    },
    [showToast],
  );

  return { busy, run };
}
void useActionRunner;

/* -------------------------------------------------------------------------- */
/* Blocs d'information                                                        */
/* -------------------------------------------------------------------------- */

const NOTE_ICONS = {
  info: Info,
  warning: TriangleAlert,
  success: CheckCircle2,
  danger: AlertCircle,
  ai: Sparkles,
};

export function InfoNote({ tone = 'info', title = '', children }) {
  const Icon = NOTE_ICONS[tone] || Info;
  return (
    <div className={`rc-note rc-note--${tone}`} role={tone === 'danger' ? 'alert' : undefined}>
      <Icon size={18} aria-hidden="true" className="rc-note__icon" />
      <div className="rc-note__body">
        {title ? <strong className="rc-note__title">{title}</strong> : null}
        <div>{children}</div>
      </div>
    </div>
  );
}

export function DetailList({ items = [] }) {
  return (
    <dl className="rc-detail-list">
      {items
        .filter((item) => item && item.value !== undefined && item.value !== null && item.value !== '')
        .map((item) => (
          <div key={item.label} className="rc-detail-list__row">
            <dt>{item.label}</dt>
            <dd>{item.value}</dd>
          </div>
        ))}
    </dl>
  );
}

export function SkillTierBadge({ tier }) {
  const map = {
    must_have: { tone: 'purple', label: "Indispensable à l'arrivée" },
    nice_to_have: { tone: 'info', label: 'Souhaitable' },
    learnable: { tone: 'neutral', label: 'Apprenable après embauche' },
  };
  const meta = map[tier] || { tone: 'neutral', label: tier || '—' };
  return <StatusBadge tone={meta.tone} label={meta.label} size="sm" />;
}

/** Rappel de l'étape courante + « qui a la balle ». */
export function StepHint({ rec }) {
  if (!rec) return null;
  const step = getStepMeta(rec.currentStep);
  return (
    <p className="rc-step-hint">
      <span className="rc-pill">Étape {rec.currentStep}/9 · {step.label}</span>
      <span className="rc-muted">
        Qui a la balle : <strong>{rec.currentActor}</strong>
      </span>
    </p>
  );
}

/* -------------------------------------------------------------------------- */
/* Historiques                                                                */
/* -------------------------------------------------------------------------- */

export function HistoryList({ title = 'Historique', entries = [], emptyLabel = 'Aucune entrée.' }) {
  return (
    <div className="rc-history">
      <h4 className="rc-history__title">{title}</h4>
      {entries.length === 0 ? (
        <p className="rc-muted">{emptyLabel}</p>
      ) : (
        <ol className="rc-history__list">
          {entries.map((entry, index) => (
            <li key={entry.id || `${entry.date}-${index}`} className="rc-history__item">
              <span className="rc-history__dot" aria-hidden="true" />
              <div className="rc-history__content">
                <p className="rc-history__head">
                  <strong>{entry.action || entry.stage || entry.to || 'Mise à jour'}</strong>
                  <span className="rc-history__meta">
                    {entry.date}
                    {entry.actor ? ` · ${entry.actor}` : ''}
                    {entry.role ? ` (${entry.role})` : ''}
                  </span>
                </p>
                {entry.reason ? <p className="rc-history__text">{entry.reason}</p> : null}
                {entry.from || entry.to ? (
                  <p className="rc-history__diff">
                    {entry.from ? <span className="rc-history__from">{entry.from}</span> : null}
                    {entry.from && entry.to ? <span aria-hidden="true"> → </span> : null}
                    {entry.to ? <span className="rc-history__to">{entry.to}</span> : null}
                  </p>
                ) : null}
                {entry.before || entry.after ? (
                  <p className="rc-history__diff">
                    {entry.before ? <span className="rc-history__from">{entry.before}</span> : null}
                    {entry.after ? (
                      <>
                        <span aria-hidden="true"> → </span>
                        <span className="rc-history__to">{entry.after}</span>
                      </>
                    ) : null}
                  </p>
                ) : null}
                {entry.strategy ? <p className="rc-history__text">Stratégie : {entry.strategy}</p> : null}
                {entry.confirmedBy ? (
                  <p className="rc-history__text">
                    Proposition de l’assistant IA confirmée par <strong>{entry.confirmedBy}</strong>.
                  </p>
                ) : null}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Formulaire : bloc d'actions                                                */
/* -------------------------------------------------------------------------- */

export function FormActions({ children }) {
  return <div className="rc-form-actions">{children}</div>;
}

export function FieldGrid({ children, columns = 2 }) {
  return <div className={`rc-field-grid rc-field-grid--${columns}`}>{children}</div>;
}

export function CheckLine({ checked, onChange, label, hint, disabled = false }) {
  return (
    <label className={`rc-checkline${disabled ? ' rc-checkline--disabled' : ''}`}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} disabled={disabled} />
      <span>
        <strong>{label}</strong>
        {hint ? <span className="rc-checkline__hint">{hint}</span> : null}
      </span>
    </label>
  );
}

export function ProgressBar({ value = 0, max = 100, label = '' }) {
  const pct = max > 0 ? Math.min(100, Math.round((Number(value) / max) * 100)) : 0;
  return (
    <div className="rc-progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label || 'Progression'}>
      <span className="rc-progress__fill" style={{ width: `${pct}%` }} />
    </div>
  );
}
