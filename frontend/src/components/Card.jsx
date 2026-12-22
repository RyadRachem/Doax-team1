import './Card.css';

export function Card({ children, padding = 'md', className = '', as: Component = 'section', ...props }) {
  return (
    <Component
      className={`rc-card rc-card--pad-${padding} ${className}`.trim()}
      {...props}
    >
      {children}
    </Component>
  );
}
