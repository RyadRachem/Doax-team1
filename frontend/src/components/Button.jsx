import { useRef, useState } from 'react';
import './Button.css';

/**
 * Bouton partagé Recrutia.
 * L'orange (--orange-500) est réservé exclusivement à la variante "primary".
 * Si onClick renvoie une promesse, le bouton reste désactivé (avec indicateur) jusqu'à sa fin :
 * un double clic ne peut pas relancer l'opération.
 */
export function Button({
  children,
  variant = 'secondary',
  size = 'md',
  type = 'button',
  fullWidth = false,
  loading = false,
  disabled = false,
  icon: Icon,
  className = '',
  onClick,
  ...props
}) {
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);
  const busy = loading || pending;

  function handleClick(event) {
    if (inFlight.current) { event.preventDefault(); return; }
    const result = onClick?.(event);
    if (result && typeof result.then === 'function') {
      inFlight.current = true;
      setPending(true);
      Promise.resolve(result).catch(() => {}).finally(() => { inFlight.current = false; setPending(false); });
    }
  }

  const classes = [
    'rc-btn',
    `rc-btn--${variant}`,
    `rc-btn--${size}`,
    fullWidth ? 'rc-btn--full' : '',
    busy ? 'rc-btn--loading' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <button
      type={type}
      className={classes}
      disabled={disabled || busy}
      aria-busy={busy ? 'true' : undefined}
      onClick={onClick ? handleClick : undefined}
      {...props}
    >
      {busy ? (
        <span className="rc-btn__spinner" aria-hidden="true" />
      ) : Icon ? (
        <Icon size={18} strokeWidth={2} aria-hidden="true" />
      ) : null}
      <span>{children}</span>
    </button>
  );
}
