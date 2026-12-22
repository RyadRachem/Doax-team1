import { Check, Circle, Hourglass, Undo2, XCircle } from 'lucide-react';
import { WORKFLOW_STEPS } from '../config/workflow.js';
import './ProgressTracker.css';

/**
 * Traqueur visuel des 9 étapes du workflow + « qui a la balle ».
 * @param {{ rec: object, showActor?: boolean, compact?: boolean }} props
 */
export function ProgressTracker({ rec, showActor = true, compact = false }) {
  if (!rec) return null;
  const closed = ['accepted', 'closed'].includes(rec.status) || rec.finalDecision?.status === 'recorded';
  const rejected = rec.status === 'rejected';
  const returned = rec.status === 'returned';
  const current = Number(rec.currentStep) || 1;

  return (
    <div className={`rc-tracker${compact ? ' rc-tracker--compact' : ''}`}>
      <ol className="rc-tracker__steps" aria-label="Étapes du recrutement (9 étapes)">
        {WORKFLOW_STEPS.map((step) => {
          let state = 'upcoming';
          if (closed) state = 'done';
          else if (step.step < current) state = 'done';
          else if (step.step === current) state = rejected && step.step === 2 ? 'rejected' : returned && step.step === 1 ? 'returned' : 'current';

          const StateIcon =
            state === 'done'
              ? Check
              : state === 'current'
                ? Hourglass
                : state === 'rejected'
                  ? XCircle
                  : state === 'returned'
                    ? Undo2
                    : Circle;

          return (
            <li
              key={step.step}
              className={`rc-tracker__step rc-tracker__step--${state}`}
              aria-current={state === 'current' || state === 'returned' ? 'step' : undefined}
              title={`${step.step}. ${step.label} — ${step.actor}`}
            >
              <span className="rc-tracker__marker" aria-hidden="true">
                <StateIcon size={compact ? 12 : 14} strokeWidth={2.4} />
              </span>
              <span className="rc-tracker__num">Étape {step.step}</span>
              <span className="rc-tracker__label">
                {compact ? step.shortLabel : step.label}
              </span>
              {!compact ? <span className="rc-tracker__actor">{step.actor}</span> : null}
            </li>
          );
        })}
      </ol>

      {showActor ? (
        <div className="rc-tracker__foot">
          <span className="rc-tracker__ball">
            {closed || rejected ? (
              <>
                <Check size={14} aria-hidden="true" />
                <span>
                  {rejected
                    ? 'Demande refusée — dossier clôturé'
                    : rec.status === 'closed'
                      ? 'Clôturé sans candidat retenu'
                      : 'Recrutement pourvu — décision enregistrée'}
                </span>
              </>
            ) : (
              <>
                <Hourglass size={14} aria-hidden="true" />
                <span>
                  <strong>Qui a la balle :</strong> {rec.currentActor}
                </span>
              </>
            )}
          </span>
          <span className="rc-tracker__step-count">
            Étape {closed ? 9 : current}/9 · {WORKFLOW_STEPS.find((s) => s.step === current)?.label}
          </span>
        </div>
      ) : null}
    </div>
  );
}
