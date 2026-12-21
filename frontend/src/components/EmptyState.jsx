import { RecruliaMark } from './RecruliaMark.jsx';
import { Button } from './Button.jsx';
import './EmptyState.css';

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
  action = null,
  markSize = 40,
  className = '',
}) {
  return (
    <div className={`rc-empty ${className}`.trim()}>
      <RecruliaMark size={markSize} />
      <div className="rc-empty__content">
        <h2 className="rc-empty__title">{title}</h2>
        {description ? <p className="rc-empty__desc">{description}</p> : null}
      </div>
      {action ? (
        action
      ) : actionLabel && onAction ? (
        <Button variant="primary" onClick={onAction}>
          {actionLabel}
        </Button>
      ) : null}
    </div>
  );
}
