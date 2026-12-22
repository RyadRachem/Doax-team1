import './WorkspaceWatermark.css';

/**
 * Filigrane décoratif bas-droite conforme aux maquettes TC/ :
 * courbes pêche/orange douces, cercle fin et silhouette de mallette.
 */
export function WorkspaceWatermark({ className = '' }) {
  return (
    <div
      className={className ? `rc-watermark ${className}` : 'rc-watermark'}
      aria-hidden="true"
    >
      <svg
        className="rc-watermark__svg"
        viewBox="0 0 640 420"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <path
          d="M90 420C140 240 310 110 560 95C605 92 630 96 640 99V420H90Z"
          fill="#FBECE0"
          fillOpacity="0.65"
        />
        <path
          d="M175 420C215 268 355 152 640 142"
          stroke="#FF8A00"
          strokeOpacity="0.62"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <circle
          cx="228"
          cy="296"
          r="30"
          stroke="#E5B78E"
          strokeOpacity="0.6"
          strokeWidth="4"
        />
        <path
          d="M210 340L248 252"
          stroke="#FF8A00"
          strokeOpacity="0.45"
          strokeWidth="3.5"
          strokeLinecap="round"
        />
        <g transform="translate(362 194) rotate(-8)" opacity="0.58">
          <path
            d="M66 28V16C66 9.37258 71.3726 4 78 4H122C128.627 4 134 9.37258 134 16V28"
            stroke="#E5B58B"
            strokeWidth="12"
            strokeLinecap="round"
          />
          <rect
            x="16"
            y="28"
            width="168"
            height="122"
            rx="16"
            fill="#EAC6A8"
          />
          <path
            d="M16 74C68 92 132 92 184 74"
            stroke="#DFB390"
            strokeWidth="6"
          />
        </g>
      </svg>
    </div>
  );
}
