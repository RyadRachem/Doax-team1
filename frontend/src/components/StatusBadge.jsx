import {
  Clock,
  Hourglass,
  Undo2,
  XCircle,
  CheckCircle2,
  Archive,
} from 'lucide-react';
import './StatusBadge.css';

const STATUS_META = {
  progress: {
    icon: Clock,
    defaultLabel: 'En cours',
  },
  waiting: {
    icon: Hourglass,
    defaultLabel: 'En attente',
  },
  returned: {
    icon: Undo2,
    defaultLabel: 'Retournée pour précisions',
  },
  rejected: {
    icon: XCircle,
    defaultLabel: 'Refusée',
  },
  accepted: {
    icon: CheckCircle2,
    defaultLabel: 'Validée',
  },
  closed: {
    icon: Archive,
    defaultLabel: 'Clôturée',
  },
};

/**
 * Badge de statut accessible : toujours icône + texte, jamais la couleur seule.
 * "returned" (ambre + flèche retour) et "rejected" (rouge + croix) sont visuellement distincts.
 */
export function StatusBadge({ status = 'progress', label, className = '' }) {
  const meta = STATUS_META[status] ?? STATUS_META.progress;
  const Icon = meta.icon;
  const text = label || meta.defaultLabel;

  return (
    <span className={`rc-badge rc-badge--${status} ${className}`.trim()}>
      <Icon size={14} strokeWidth={2.2} className="rc-badge__icon" aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}
