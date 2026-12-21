import { useState } from 'react';
import { CheckCircle2, Undo2, XCircle } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { SKILL_TIER_KEYS } from '../../config/workflow.js';
import { useAuth } from '../../auth/useAuth.js';
import { reviewRecruitmentRequest, useRecruitmentStore } from '../../services/recruitmentService.js';

export default function DrhRequestsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [reasons, setReasons] = useState({});

  function handleDecision(recId, decision) {
    const reason = (reasons[recId] || '').trim();
    if ((decision === 'return' || decision === 'reject') && !reason) {
      showToast({
        message: 'Un motif explicite est obligatoire pour retourner ou refuser une demande.',
        tone: 'error',
      });
      return;
    }

    try {
      reviewRecruitmentRequest({
        id: recId,
        decision,
        reason,
        actor: user || 'Samira Haddad',
      });

      showToast({
        message:
          decision === 'approve'
            ? `Demande ${recId} approuvée et passée à l'étape Grille d'évaluation.`
            : decision === 'return'
              ? `Demande ${recId} retournée au Responsable pour précisions.`
              : `Demande ${recId} refusée avec motif enregistré.`,
        tone: decision === 'approve' ? 'success' : 'info',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Action impossible sur cette demande.',
        tone: 'error',
      });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Demandes de recrutement</h1>
          <p className="rc-page-header__subtitle">
            Revue des besoins et compétences, approbation, retour pour précisions ou refus motivé.
          </p>
        </div>
      </div>

      <div className="rc-stack">
        {recruitments.map((rec) => (
          <Card key={rec.id}>
            <div className="rc-row-between">
              <div>
                <div className="rc-row">
                  <h2>{rec.title}</h2>
                  <StatusBadge status={rec.status} />
                </div>
                <p className="rc-muted">
                  {rec.id} · Demandé par {rec.requestedBy} ({rec.department}) · {rec.contractType}
                </p>
              </div>
              <span className="rc-pill">Étape {rec.currentStep} / 9</span>
            </div>

            <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p>

            <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
              {(rec.skills || []).map((s, idx) => (
                <span key={`${s.name || 'skill'}-${idx}`} className="rc-pill">
                  {s.name || 'Compétence'} · {SKILL_TIER_KEYS[s.tier] || s.level || 'Non précisée'}
                </span>
              ))}
            </div>

            {rec.currentStep <= 2 && rec.status !== 'rejected' ? (
              <div
                className="rc-stack-sm"
                style={{
                  marginTop: 'var(--space-4)',
                  paddingTop: 'var(--space-4)',
                  borderTop: '1px solid var(--border)',
                }}
              >
                <input
                  type="text"
                  className="rc-input-inline"
                  placeholder="Motif / commentaire DRH (obligatoire pour retour ou refus)..."
                  value={reasons[rec.id] ?? ''}
                  onChange={(e) => setReasons((prev) => ({ ...prev, [rec.id]: e.target.value }))}
                />
                <div className="rc-row">
                  <Button
                    variant="primary"
                    size="sm"
                    icon={CheckCircle2}
                    onClick={() => handleDecision(rec.id, 'approve')}
                  >
                    Approuver le besoin
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={Undo2}
                    onClick={() => handleDecision(rec.id, 'return')}
                  >
                    Retourner pour précisions
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    icon={XCircle}
                    onClick={() => handleDecision(rec.id, 'reject')}
                  >
                    Refuser
                  </Button>
                </div>
              </div>
            ) : null}
          </Card>
        ))}
      </div>
    </div>
  );
}
