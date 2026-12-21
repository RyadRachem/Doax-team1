import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Clock,
  Hourglass,
  Info,
  MinusCircle,
  OctagonAlert,
  Sparkles,
  Undo2,
  XCircle,
} from 'lucide-react';
import { useI18n } from '../i18n/index.jsx';
import './StatusBadge.css';

/**
 * 12 tons de badge distincts (icône + texte, jamais la couleur seule).
 * "returned" (ambre + flèche retour) et "rejected" (rouge + croix) sont visuellement distincts.
 */
const STATUS_META = {
  progress: { icon: Clock, defaultLabel: 'En cours' },
  waiting: { icon: Hourglass, defaultLabel: 'En attente' },
  returned: { icon: Undo2, defaultLabel: 'Retournée pour précisions' },
  rejected: { icon: XCircle, defaultLabel: 'Refusée' },
  accepted: { icon: CheckCircle2, defaultLabel: 'Validée' },
  closed: { icon: Archive, defaultLabel: 'Clôturée' },
  info: { icon: Info, defaultLabel: 'Information' },
  success: { icon: CheckCircle2, defaultLabel: 'Succès' },
  warning: { icon: AlertTriangle, defaultLabel: 'À surveiller' },
  danger: { icon: OctagonAlert, defaultLabel: 'Critique' },
  purple: { icon: Sparkles, defaultLabel: 'Spécial' },
  neutral: { icon: MinusCircle, defaultLabel: 'Neutre' },
};

const BADGE_STATUS_KEYS = Object.keys(STATUS_META);
void BADGE_STATUS_KEYS;

/**
 * @param {{ status?: string, tone?: string, label?: string, size?: 'sm'|'md', icon?: Function, className?: string }} props
 */
export function StatusBadge({ status, tone, label, size = 'md', icon, className = '' }) {
  const { t, tr } = useI18n();
  const key = tone || status || 'progress';
  const meta = STATUS_META[key] ?? STATUS_META.neutral;
  const Icon = icon || meta.icon;
  const text = label ? tr(label) : t(`status.${STATUS_META[key] ? key : 'neutral'}`);

  return (
    <span
      className={`rc-badge rc-badge--${STATUS_META[key] ? key : 'neutral'} rc-badge--${size} ${className}`.trim()}
      data-tone={key}
    >
      <Icon size={size === 'sm' ? 12 : 14} strokeWidth={2.2} className="rc-badge__icon" aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}
