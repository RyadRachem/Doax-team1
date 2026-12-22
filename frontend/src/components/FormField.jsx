import { AlertCircle } from 'lucide-react';
import './FormField.css';

export function FormField({
  id,
  label,
  error,
  hint,
  required = false,
  endAdornment = null,
  className = '',
  children,
  ...inputProps
}) {
  const errorId = error ? `${id}-error` : undefined;
  const hintId = hint && !error ? `${id}-hint` : undefined;
  const describedBy = [errorId, hintId].filter(Boolean).join(' ') || undefined;

  return (
    <div className={`rc-field ${error ? 'rc-field--error' : ''} ${className}`.trim()}>
      {label ? (
        <label htmlFor={id} className="rc-field__label">
          <span>{label}</span>
          {required ? (
            <span className="rc-field__required" aria-hidden="true">
              *
            </span>
          ) : null}
        </label>
      ) : null}

      <div className="rc-field__control-wrap">
        {children ?? (
          <input
            id={id}
            className={`rc-field__input ${endAdornment ? 'rc-field__input--with-end' : ''}`.trim()}
            aria-invalid={error ? 'true' : undefined}
            aria-describedby={describedBy}
            required={required}
            {...inputProps}
          />
        )}
        {endAdornment ? <div className="rc-field__end">{endAdornment}</div> : null}
      </div>

      {error ? (
        <p id={errorId} className="rc-field__error" role="alert">
          <AlertCircle size={15} aria-hidden="true" />
          <span>{error}</span>
        </p>
      ) : hint ? (
        <p id={hintId} className="rc-field__hint">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
