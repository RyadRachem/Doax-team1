import './Avatar.css';

/**
 * Avatar circulaire (exception explicite au rayon 12 px).
 */
export function Avatar({ initials = 'DX', tone = 'cream', size = 'md', name = '' }) {
  return (
    <span
      className={`rc-avatar rc-avatar--${tone} rc-avatar--${size}`}
      aria-label={name || undefined}
      aria-hidden={name ? undefined : 'true'}
    >
      {initials}
    </span>
  );
}
