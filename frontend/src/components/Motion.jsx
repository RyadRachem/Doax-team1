import { useEffect, useRef, useState } from 'react';

function prefersReducedMotion() {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function hasSeenOnce(onceKey) {
  if (!onceKey) return false;
  try {
    return window.sessionStorage.getItem(onceKey) === '1';
  } catch {
    return false;
  }
}

function useScrollReveal({ threshold = 0.08, rootMargin = '0px 0px -24px 0px' } = {}) {
  const ref = useRef(null);
  const [isVisible, setIsVisible] = useState(() => {
    if (typeof window === 'undefined' || !('IntersectionObserver' in window)) return true;
    return prefersReducedMotion();
  });

  useEffect(() => {
    if (isVisible) return undefined;
    const node = ref.current;
    if (!node) return undefined;

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setIsVisible(true);
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold, rootMargin },
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [isVisible, threshold, rootMargin]);

  return { ref, isVisible };
}

/**
 * Subtle fade-in + upward reveal wrapper powered by IntersectionObserver.
 */
export function Reveal({
  children,
  delay = 0,
  className = '',
  style,
  as: Tag = 'div',
  ...rest
}) {
  const { ref, isVisible } = useScrollReveal();
  const mergedClass = `rc-reveal ${isVisible ? 'rc-reveal--visible' : ''} ${className}`.trim();
  const mergedStyle = delay ? { ...style, '--reveal-delay': `${delay}ms` } : style;

  return (
    <Tag ref={ref} className={mergedClass} style={mergedStyle} {...rest}>
      {children}
    </Tag>
  );
}

/**
 * Brand-colored loading spinner for real asynchronous operations.
 */
export function Spinner({ size = 'md', label = 'Chargement…', className = '' }) {
  return (
    <span
      className={`rc-spinner rc-spinner--${size} ${className}`.trim()}
      role="status"
      aria-label={label}
    />
  );
}

/**
 * Subtle typewriter effect that runs once per session key (or mount).
 * Immediately displays full text when reduced motion is preferred.
 */
export function TypewriterText({
  text = '',
  speed = 24,
  onceKey = '',
  className = '',
  hideCursorOnDone = true,
}) {
  const skipAnimation = !text || prefersReducedMotion() || hasSeenOnce(onceKey);
  const [count, setCount] = useState(() => (skipAnimation ? text.length : 0));

  useEffect(() => {
    if (skipAnimation) return undefined;

    let current = 0;
    const intervalId = window.setInterval(() => {
      current += 1;
      setCount(current);
      if (current >= text.length) {
        window.clearInterval(intervalId);
        if (onceKey) {
          try {
            window.sessionStorage.setItem(onceKey, '1');
          } catch {
            // Ignore storage errors
          }
        }
      }
    }, speed);

    return () => window.clearInterval(intervalId);
  }, [text, speed, onceKey, skipAnimation]);

  const displayed = skipAnimation ? text : text.slice(0, count);
  const isDone = skipAnimation || count >= text.length;

  return (
    <span className={`rc-typewriter ${className}`.trim()}>
      {displayed}
      {!isDone || !hideCursorOnDone ? (
        <span className="rc-typewriter__cursor" aria-hidden="true" />
      ) : null}
    </span>
  );
}

/**
 * Lightweight decorative floating geometric shapes with optional desktop parallax.
 * Always pointer-events: none and aria-hidden.
 */
export function FloatingShapes({ parallax = true }) {
  const layerRef = useRef(null);

  useEffect(() => {
    if (!parallax) return undefined;
    if (prefersReducedMotion()) return undefined;
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    if (!window.matchMedia('(hover: hover) and (pointer: fine)').matches) return undefined;

    const layer = layerRef.current;
    if (!layer || !layer.parentElement) return undefined;
    const host = layer.parentElement.parentElement || layer.parentElement;

    function handleMove(event) {
      const rect = host.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const x = ((event.clientX - rect.left) / rect.width - 0.5) * 26;
      const y = ((event.clientY - rect.top) / rect.height - 0.5) * 18;
      layer.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
    }

    function handleLeave() {
      layer.style.transform = 'translate3d(0, 0, 0)';
    }

    host.addEventListener('mousemove', handleMove, { passive: true });
    host.addEventListener('mouseleave', handleLeave, { passive: true });
    return () => {
      host.removeEventListener('mousemove', handleMove);
      host.removeEventListener('mouseleave', handleLeave);
    };
  }, [parallax]);

  return (
    <div className="rc-floating-shapes" aria-hidden="true">
      <div className="rc-floating-shapes__layer" ref={layerRef}>
        <span className="rc-shape rc-shape--circle" />
        <span className="rc-shape rc-shape--circle-sm" />
        <span className="rc-shape rc-shape--ring" />
        <span className="rc-shape rc-shape--square" />
        <span className="rc-shape rc-shape--triangle" />
      </div>
    </div>
  );
}
