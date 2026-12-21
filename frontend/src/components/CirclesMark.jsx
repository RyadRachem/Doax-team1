import { useId } from 'react';
import './CirclesMark.css';

/**
 * Motif géométrique Recrutia : deux cercles superposés (~35 % de recouvrement)
 * lavande à gauche, orange à droite, intersection crème.
 *
 * @param {object} props
 * @param {number} [props.size=28] Hauteur du motif (diamètre de chaque cercle en px).
 * @param {string} [props.className] Classes CSS additionnelles.
 * @param {boolean} [props.decorative=true] Masque le SVG aux lecteurs d'écran lorsqu'il est décoratif.
 * @param {string} [props.label='Recrutia'] Libellé accessible si decorative=false.
 */
export function CirclesMark({
  size = 28,
  className = '',
  decorative = true,
  label = 'Recrutia',
  animated,
}) {
  const clipId = useId();
  const width = Math.round(size * 1.65);
  const shouldAnimate = animated ?? !decorative;

  return (
    <svg
      className={`rc-circles-mark ${shouldAnimate ? 'rc-circles-mark--animated' : ''} ${className}`.trim()}
      width={width}
      height={size}
      viewBox="0 0 165 100"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden={decorative ? 'true' : undefined}
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : label}
    >
      <defs>
        <clipPath id={clipId}>
          <circle cx="50" cy="50" r="50" />
        </clipPath>
      </defs>
      <circle className="rc-circles-mark__left" cx="50" cy="50" r="50" fill="var(--lavender-400)" />
      <circle className="rc-circles-mark__right" cx="115" cy="50" r="50" fill="var(--orange-500)" />
      <circle
        className="rc-circles-mark__right"
        cx="115"
        cy="50"
        r="50"
        fill="var(--cream-200)"
        clipPath={`url(#${clipId})`}
      />
    </svg>
  );
}
