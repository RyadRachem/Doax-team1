import { WORKFLOW_STEPS } from '../config/workflow.js';
import './StepProgressBar.css';

/**
 * Barre horizontale à 9 segments fidèle aux maquettes TC/ (« Étape X sur 9 : ... »).
 * Terminés = lavande (#96A6DA), en cours = orange (#FF8A00), restants = pêche doux (#FBE8D2).
 */
export function StepProgressBar({
  currentStep = 1,
  status = 'progress',
  labelOverride = '',
  showLabel = true,
  className = '',
}) {
  const closed = status === 'accepted' || status === 'closed';
  const stepNum = closed ? 9 : Math.min(9, Math.max(1, Number(currentStep) || 1));
  const stepMeta = WORKFLOW_STEPS.find((s) => s.step === stepNum);
  const label = labelOverride || stepMeta?.label || '';

  return (
    <div className={`rc-stepbar ${className}`.trim()}>
      {showLabel ? (
        <p className="rc-stepbar__caption">
          Étape {stepNum} sur 9{label ? ` : ${label}` : ''}
        </p>
      ) : null}
      <ol
        className="rc-stepbar__track"
        aria-label={`Progression du recrutement : étape ${stepNum} sur 9`}
      >
        {WORKFLOW_STEPS.map((step) => {
          let state = 'upcoming';
          if (closed || step.step < stepNum) {
            state = 'done';
          } else if (step.step === stepNum) {
            if (status === 'rejected') state = 'rejected';
            else if (status === 'returned') state = 'returned';
            else state = 'current';
          }
          return (
            <li
              key={step.step}
              className={`rc-stepbar__seg rc-stepbar__seg--${state}`}
              title={`${step.step}. ${step.label} (${step.actor})`}
              aria-current={step.step === stepNum ? 'step' : undefined}
            />
          );
        })}
      </ol>
    </div>
  );
}
