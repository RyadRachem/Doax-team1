import './Button.css';

/**
 * Bouton partagé Recrutia.
 * L'orange (--orange-500) est réservé exclusivement à la variante "primary".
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
  ...props
}) {
  const classes = [
    'rc-btn',
    `rc-btn--${variant}`,
    `rc-btn--${size}`,
    fullWidth ? 'rc-btn--full' : '',
    loading ? 'rc-btn--loading' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <button
      type={type}
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading ? 'true' : undefined}
      {...props}
    >
      {loading ? (
        <span className="rc-btn__spinner" aria-hidden="true" />
      ) : Icon ? (
        <Icon size={18} strokeWidth={2} aria-hidden="true" />
      ) : null}
      <span>{children}</span>
    </button>
  );
}
