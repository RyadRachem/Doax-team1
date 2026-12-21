import { useState } from 'react';
import { CalendarPlus } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { FormField } from '../../components/FormField.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { scheduleInterview, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function InternePlansPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments, candidates } = useRecruitmentStore();

  const [recruitmentId, setRecruitmentId] = useState('REC-2026-041');
  const rec = recruitments.find((r) => r.id === recruitmentId) ?? recruitments[0];
  const recCandidates = candidates.filter(
    (c) => c.recruitmentId === rec?.id && c.stage !== 'rejected',
  );

  const [candidateId, setCandidateId] = useState(recCandidates[0]?.id ?? 'cand-104');
  const [interviewType, setInterviewType] = useState('Entretien technique & métier');
  const [date, setDate] = useState('2026-12-27');
  const [time, setTime] = useState('10:30');
  const [modality, setModality] = useState('Visioconférence (Teams)');
  const [evaluators, setEvaluators] = useState(['Mehdi Toumi', 'Amel Khelifi']);

  function handlePlan(e) {
    e.preventDefault();
    if (!rec) return;
    scheduleInterview({
      recruitmentId: rec.id,
      candidateId: candidateId || recCandidates[0]?.id,
      type: interviewType,
      date,
      time,
      modality,
      evaluators,
      assignedSkills: rec.skills.map((s) => s.name),
      actor: user?.name || 'Amel Khelifi',
    });
    showToast({
      message: `Entretien planifié le ${date} à ${time} avec affectation des compétences.`,
      tone: 'success',
    });
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Plans d&apos;évaluation</h1>
          <p className="rc-page-header__subtitle">
            Association des compétences à évaluer, choix du type d&apos;entretien et affectation des évaluateurs.
          </p>
        </div>
      </div>

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Affecter et planifier un entretien</h2>
          <form className="rc-stack" onSubmit={handlePlan}>
            <FormField id="plan-rec" label="Dossier de recrutement">
              <select
                id="plan-rec"
                className="rc-field__input"
                value={recruitmentId}
                onChange={(e) => {
                  setRecruitmentId(e.target.value);
                  const first = candidates.find(
                    (c) => c.recruitmentId === e.target.value && c.stage !== 'rejected',
                  );
                  if (first) setCandidateId(first.id);
                }}
              >
                {recruitments.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.id} — {r.title}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField id="plan-cand" label="Candidat présélectionné">
              <select
                id="plan-cand"
                className="rc-field__input"
                value={candidateId}
                onChange={(e) => setCandidateId(e.target.value)}
              >
                {recCandidates.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} (Adéquation {c.matchScore} %)
                  </option>
                ))}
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
              <span className="rc-kpi__label">Évaluateurs affectés</span>
              <div className="rc-row">
                {['Mehdi Toumi', 'Amel Khelifi'].map((name) => {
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
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Compétences de la grille ({rec?.id})</h2>
          <div className="rc-stack-sm">
            {rec?.skills.map((s) => (
              <div
                key={s.name}
                className="rc-row-between"
                style={{
                  padding: 'var(--space-3)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                }}
              >
                <div>
                  <strong>{s.name}</strong>
                  <div className="rc-muted">{s.level}</div>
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
