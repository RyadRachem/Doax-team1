import { useState } from 'react';
import { UserCheck, MessageSquarePlus } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import {
  saveResponsableShortlistOpinion,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

export default function ResponsableShortlistsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { candidates, recruitments } = useRecruitmentStore();
  const [opinions, setOpinions] = useState({});

  const shortlisted = candidates.filter(
    (c) => c.stage === 'shortlisted' || c.stage === 'interview' || c.stage === 'finalist',
  );

  async function handleSaveOpinion(candidateId) {
    const cand = candidates.find((c) => c.id === candidateId);
    const existing =
      typeof cand?.responsableOpinion === 'string'
        ? cand.responsableOpinion
        : cand?.responsableOpinion?.comment ?? '';
    const text = (opinions[candidateId] ?? existing).trim();
    if (!text) {
      showToast({ message: 'Veuillez saisir un avis avant d’enregistrer.', tone: 'error' });
      return;
    }
    try {
      await saveResponsableShortlistOpinion({
        candidateId,
        opinion: text,
        actor: user?.name || 'Nassim Benali',
      });
      showToast({ message: 'Avis du responsable enregistré.', tone: 'success' });
    } catch (err) {
      showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Présélections à consulter</h1>
          <p className="rc-page-header__subtitle">
            Profils présélectionnés par le recruteur, preuves de compétences et avis du responsable.
          </p>
        </div>
      </div>

      {shortlisted.length === 0 ? (
        <Card>
          <EmptyState
            icon={UserCheck}
            title="Aucune présélection disponible"
            description="Les profils présélectionnés par le recruteur apparaîtront ici pour consultation."
          />
        </Card>
      ) : (
        <div className="rc-stack">
          {shortlisted.map((cand) => {
            const rec = recruitments.find((r) => r.id === cand.recruitmentId);
            const existingOpinion =
              typeof cand.responsableOpinion === 'string'
                ? cand.responsableOpinion
                : cand.responsableOpinion?.comment ?? '';
            return (
              <Card key={cand.id}>
                <div className="rc-row-between">
                  <div>
                    <div className="rc-row">
                      <h2>{cand.name}</h2>
                      <StatusBadge status="accepted" label={`Adéquation ${cand.matchScore} %`} />
                    </div>
                    <p className="rc-muted">
                      {rec?.title} ({cand.recruitmentId}) · {cand.city} · {cand.experienceYears} ans d&apos;expérience
                    </p>
                  </div>
                  <span className="rc-pill">{cand.source}</span>
                </div>

                <p style={{ marginTop: 'var(--space-3)' }}>{cand.cvSummary}</p>

                <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
                  {cand.skillsEvidence.map((ev) => (
                    <span key={ev.skill} className="rc-pill">
                      {ev.skill} : {ev.level}
                    </span>
                  ))}
                </div>

                <div className="rc-row" style={{ marginTop: 'var(--space-4)' }}>
                  <input
                    type="text"
                    className="rc-input-inline"
                    style={{ flex: 1, minWidth: 260 }}
                    placeholder="Votre avis sur cette présélection..."
                    value={opinions[cand.id] ?? existingOpinion}
                    onChange={(e) =>
                      setOpinions((prev) => ({ ...prev, [cand.id]: e.target.value }))
                    }
                  />
                  <Button
                    variant="primary"
                    size="sm"
                    icon={MessageSquarePlus}
                    onClick={() => handleSaveOpinion(cand.id)}
                  >
                    Enregistrer mon avis
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
