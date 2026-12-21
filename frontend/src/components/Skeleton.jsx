import './Skeleton.css';

export function Skeleton({ width = '100%', height = 20, className = '' }) {
  return (
    <span
      className={`rc-skeleton ${className}`.trim()}
      style={{ width, height: typeof height === 'number' ? `${height}px` : height }}
      aria-hidden="true"
    />
  );
}
