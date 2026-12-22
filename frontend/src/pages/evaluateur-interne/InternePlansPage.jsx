import { useState } from 'react';
import { CalendarPlus } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { FormField } from '../../components/FormField.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { ROLES, SKILL_TIER_KEYS } from '../../config/workflow.js';
import { scheduleInterview, useRecruitmentStore } from '../../services/recruitmentService.js';
import { guardSubmit } from '../../components/guardSubmit.js';
import { CvEvidencePanel } from '../../components/evaluator/CvEvidencePanel.jsx';
import { demo } from '../../services/agentApi.js';

export default function InternePlansPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments, candidates, users } = useRecruitmentStore();

  const operationalEvaluators = users.filter(
    (u) => u.role === ROLES.EVALUATEUR_OPERATIONNEL,
  );
  const operationalNames = operationalEvaluators.map((u) => u.name);

  const [recruitmentId, setRecruitmentId] = useState(recruitments[0]?.id ?? 'REC-2026-041');
  const rec = recruitments.find((r) => r.id === recruitmentId) ?? recruitments[0];
  const recCandidates = candidates.filter(
    (c) => c.recruitmentId === rec?.id && c.stage !== 'rejected',
  );

  const [candidateId, setCandidateId] = useState(recCandidates[0]?.id ?? '');
  const [interviewType, setInterviewType] = useState('Entretien technique & métier');
  const [date, setDate] = useState('2026-12-27');
  const [time, setTime] = useState('10:30');
  const [modality, setModality] = useState('Visioconférence (Teams)');
  const [evaluators, setEvaluators] = useState(() =>
    operationalNames.length > 0 ? [operationalNames[0]] : [],
  );

  if (!rec) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Aucun recrutement disponible"
          description="Aucun dossier actif ne nécessite de planification pour le moment."
        />
      </div>
    );
  }

  async function handlePlan(e) {
    e.preventDefault();
    const validSelected = evaluators.filter((name) => operationalNames.includes(name));
    if (validSelected.length === 0) {
      showToast({
        message: 'Sélectionnez au moins un évaluateur opérationnel habilité.',
        tone: 'error',
      });
      return;
    }
    const targetCandidateId = candidateId || recCandidates[0]?.id;
    if (!targetCandidateId) {
      showToast({
        message: 'Aucun candidat éligible pour ce recrutement.',
        tone: 'error',
      });
      return;
    }

    try {
      await scheduleInterview({
        recruitmentId: rec.id,
        candidateId: targetCandidateId,
        type: interviewType,
        date,
        time,
        modality,
        evaluators: validSelected,
        assignedSkills: (rec.skills || []).map((s) => s.name),
        actor: user || 'Amel Khelifi',
      });
      showToast({
        message: `Entretien planifié le ${date} à ${time} avec ${validSelected.join(', ')}.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de planifier cet entretien.',
        tone: 'error',
      });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Plans d&apos;évaluation</h1>
          <p className="rc-page-header__subtitle">
            Association des compétences à évaluer, choix du type d&apos;entretien et affectation des évaluateurs opérationnels.
          </p>
        </div>
      </div>

      {!demo ? <div style={{ marginBottom: 'var(--space-4)' }}><CvEvidencePanel recruitments={recruitments} /></div> : null}

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Affecter et planifier un entretien</h2>
          <form className="rc-stack" onSubmit={guardSubmit(handlePlan)}>
            <FormField id="plan-rec" label="Dossier de recrutement">
              <select
                id="plan-rec"
                className="rc-field__input"
                value={rec.id}
                onChange={(e) => {
                  setRecruitmentId(e.target.value);
                  const first = candidates.find(
                    (c) => c.recruitmentId === e.target.value && c.stage !== 'rejected',
                  );
                  setCandidateId(first?.id ?? '');
                }}
              >
                {recruitments.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.title}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField id="plan-cand" label="Candidat présélectionné">
              <select
                id="plan-cand"
                className="rc-field__input"
                value={candidateId || recCandidates[0]?.id || ''}
                onChange={(e) => setCandidateId(e.target.value)}
              >
                {recCandidates.length === 0 ? (
                  <option value="">Aucun candidat disponible</option>
                ) : (
                  recCandidates.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} (Adéquation {c.matchScore} %)
                    </option>
                  ))
                )}
              </select>
            </FormField>

            <FormField
              id="plan-type"
              label="Type d'entretien"
              value={interviewType}
              onChange={(e) => setInterviewType(e.target.value)}
            />

            <div className="rc-row">
              <FormField
                id="plan-date"
                label="Date"
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
              />
              <FormField
                id="plan-time"
                label="Heure"
                type="time"
                value={time}
                onChange={(e) => setTime(e.target.value)}
              />
            </div>

            <FormField
              id="plan-mod"
              label="Modalité"
              value={modality}
              onChange={(e) => setModality(e.target.value)}
            />

            <div className="rc-stack-sm">
              <span className="rc-kpi__label">Évaluateurs opérationnels affectés</span>
              <div className="rc-row">
                {operationalNames.map((name) => {
                  const active = evaluators.includes(name);
                  return (
                    <button
                      key={name}
                      type="button"
                      className={`rc-tab ${active ? 'rc-tab--active' : ''}`}
                      onClick={() =>
                        setEvaluators((prev) =>
                          prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name],
                        )
                      }
                    >
                      {name}
                    </button>
                  );
                })}
              </div>
            </div>

            <Button type="submit" variant="primary" icon={CalendarPlus}>
              Créer le créneau d&apos;entretien
            </Button>
          </form>
        </Card>

        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Compétences de la grille ({rec.title})</h2>
          <div className="rc-stack-sm">
            {(rec.skills || []).map((s, idx) => (
              <div
                key={`${s.name}-${idx}`}
                className="rc-row-between"
                style={{
                  padding: 'var(--space-3)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                }}
              >
                <div>
                  <strong>{s.name}</strong>
                  <div className="rc-muted">
                    {SKILL_TIER_KEYS[s.tier] || s.level || 'Non précisée'}
                  </div>
                </div>
                <span className="rc-pill">{s.weight} %</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
