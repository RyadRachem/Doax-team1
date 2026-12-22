import { useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import './Modal.css';

/**
 * Fenêtre modale accessible (portail, focus piégé au niveau de la modale, Échap, clic sur fond).
 * @param {{ open: boolean, onClose: Function, title: string, subtitle?: string, size?: 'sm'|'md'|'lg'|'xl', children: any, footer?: any }} props
 */
export function Modal({ open, onClose, title, subtitle, size = 'md', children, footer = null }) {
  const titleId = useId();
  const dialogRef = useRef(null);
  const previousFocusRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    previousFocusRef.current = typeof document !== 'undefined' ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusTarget = dialogRef.current?.querySelector('[data-autofocus]') || dialogRef.current;
    focusTarget?.focus?.();

    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose?.();
        return;
      }
      if (event.key !== 'Tab' || !dialogRef.current) return;
      const focusables = dialogRef.current.querySelectorAll(
        'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = previousOverflow;
      const prev = previousFocusRef.current;
      if (prev && typeof prev.focus === 'function') prev.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  const content = (
    <div
      className="rc-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose?.();
      }}
    >
      <div
        ref={dialogRef}
        className={`rc-modal rc-modal--${size}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <header className="rc-modal__head">
          <div className="rc-modal__heading">
            <h2 id={titleId} className="rc-modal__title">
              {title}
            </h2>
            {subtitle ? <p className="rc-modal__subtitle">{subtitle}</p> : null}
          </div>
          <button
            type="button"
            className="rc-modal__close"
            onClick={onClose}
            aria-label="Fermer la fenêtre"
            data-autofocus
          >
            <X size={20} aria-hidden="true" />
          </button>
        </header>
        <div className="rc-modal__body">{children}</div>
        {footer ? <footer className="rc-modal__foot">{footer}</footer> : null}
      </div>
    </div>
  );

  if (typeof document === 'undefined') return content;
  return createPortal(content, document.body);
}
