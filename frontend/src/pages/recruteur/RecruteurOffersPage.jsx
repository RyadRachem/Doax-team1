import { useState } from 'react';
import { Send } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { submitOfferStrategy, useRecruitmentStore } from '../../services/recruitmentService.js';

const ALL_CHANNELS = [
  'LinkedIn',
  'Emploitic',
  'Site carrières Doxa',
  'Cooptation interne',
  'Réseau universitaire',
];

export default function RecruteurOffersPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [selectedId, setSelectedId] = useState(recruitments[0]?.id ?? '');
  const [summaryDraft, setSummaryDraft] = useState({});
  const [channelsDraft, setChannelsDraft] = useState({});

  const rec = recruitments.find((r) => r.id === selectedId) ?? recruitments[0];
  if (!rec) return null;

  const summary = summaryDraft[rec.id] ?? rec.offer?.summary ?? rec.justification;
  const channels = channelsDraft[rec.id] ?? rec.offer?.channels ?? ['LinkedIn', 'Emploitic'];

  function toggleChannel(ch) {
    const next = channels.includes(ch) ? channels.filter((c) => c !== ch) : [...channels, ch];
    setChannelsDraft((prev) => ({ ...prev, [rec.id]: next }));
  }

  function handleSubmit(e) {
    e.preventDefault();
    if (!summary.trim() || channels.length === 0) {
      showToast({
        message: 'Veuillez rédiger le texte de l’offre et sélectionner au moins un canal.',
        tone: 'error',
      });
      return;
    }
    submitOfferStrategy({
      id: rec.id,
      summary: summary.trim(),
      channels,
      actor: user?.name || 'Inès Mansouri',
    });
    showToast({
      message: `Offre et stratégie soumises à la DRH pour ${rec.title}.`,
      tone: 'success',
    });
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Offres et stratégies de sourcing</h1>
          <p className="rc-page-header__subtitle">
            Rédaction des annonces versionnées et sélection des canaux soumis à validation DRH.
          </p>
        </div>
      </div>

      <div className="rc-tabs">
        {recruitments.map((r) => (
          <button
            key={r.id}
            type="button"
            className={`rc-tab ${r.id === rec.id ? 'rc-tab--active' : ''}`}
            onClick={() => setSelectedId(r.id)}
          >
            {r.title}
          </button>
        ))}
      </div>

      <Card>
        <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
          <div>
            <div className="rc-row">
              <h2>{rec.title}</h2>
              <StatusBadge
                status={rec.offer?.status ?? 'waiting'}
                label={
                  rec.offer
                    ? `Offre ${rec.offer.version} · ${
                        rec.offer.status === 'accepted'
                          ? 'Validée'
                          : rec.offer.status === 'returned'
                            ? 'À corriger'
                            : 'En attente DRH'
                      }`
                    : 'Brouillon initial'
                }
              />
            </div>
            <p className="rc-muted">{rec.id} · {rec.location}</p>
          </div>
        </div>

        {rec.offer?.drhComment ? (
          <div className="rc-alert rc-alert--info" style={{ marginBottom: 'var(--space-4)' }}>
            <span>
              <strong>Commentaire DRH :</strong> {rec.offer.drhComment}
            </span>
          </div>
        ) : null}

        <form className="rc-stack" onSubmit={handleSubmit}>
          <label className="rc-stack-sm">
            <span className="rc-kpi__label">Descriptif de l&apos;annonce</span>
            <textarea
              className="rc-textarea"
              value={summary}
              onChange={(e) => setSummaryDraft((prev) => ({ ...prev, [rec.id]: e.target.value }))}
            />
          </label>

          <div className="rc-stack-sm">
            <span className="rc-kpi__label">Canaux de diffusion</span>
            <div className="rc-row">
              {ALL_CHANNELS.map((ch) => {
                const active = channels.includes(ch);
                return (
                  <button
                    key={ch}
                    type="button"
                    className={`rc-tab ${active ? 'rc-tab--active' : ''}`}
                    onClick={() => toggleChannel(ch)}
                  >
                    {ch}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <Button type="submit" variant="primary" icon={Send}>
              Soumettre à la DRH
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
