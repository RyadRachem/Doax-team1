import { useState } from 'react';
import { CheckCircle2, Undo2 } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { joinMeta } from '../../utils/displayRef.js';
import {
  reviewPosting,
  reviewStrategy,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

export default function DrhOffersPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [comments, setComments] = useState({});

  const withOffers = recruitments.filter(
    (r) =>
      (r.posting && r.posting.status !== 'none') ||
      (r.strategy && r.strategy.status !== 'none'),
  );

  async function handleReviewPosting(recId, decision) {
    const comment = (comments[`post-${recId}`] || '').trim();
    if (decision === 'return' && !comment) {
      showToast({
        message: 'Veuillez préciser un commentaire avant de renvoyer l’offre au recruteur.',
        tone: 'error',
      });
      return;
    }

    try {
      await reviewPosting({
        id: recId,
        decision,
        comment,
        actor: user,
      });
      showToast({
        message:
          decision === 'approve'
            ? 'Offre acceptée.'
            : 'Offre renvoyée au recruteur avec votre commentaire.',
        tone: decision === 'approve' ? 'success' : 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  async function handleReviewStrategy(recId, decision) {
    const comment = (comments[`strat-${recId}`] || '').trim();
    if (decision === 'return' && !comment) {
      showToast({
        message: 'Veuillez préciser un commentaire avant de renvoyer la stratégie.',
        tone: 'error',
      });
      return;
    }

    try {
      await reviewStrategy({
        id: recId,
        decision,
        comment,
        actor: user,
      });
      showToast({
        message:
          decision === 'approve'
            ? 'Stratégie acceptée — passage à la réception des candidatures.'
            : 'Stratégie renvoyée au recruteur avec votre commentaire.',
        tone: decision === 'approve' ? 'success' : 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Offres et stratégies</h1>
          <p className="rc-page-header__subtitle">
            Validation ou renvoi des projets d&apos;annonces et des canaux proposés par les recruteurs.
          </p>
        </div>
      </div>

      <div className="rc-stack">
        {withOffers.map((rec) => (
          <Card key={rec.id}>
            <div className="rc-row-between">
              <div>
                <div className="rc-row">
                  <h2>{rec.title}</h2>
                  {rec.posting && rec.posting.status !== 'none' ? (
                    <StatusBadge
                      status={rec.posting.status === 'approved' ? 'accepted' : rec.posting.status}
                      label={`Offre ${rec.posting.version || 'v1'}`}
                    />
                  ) : null}
                  {rec.strategy && rec.strategy.status !== 'none' ? (
                    <StatusBadge
                      status={rec.strategy.status === 'accepted' ? 'accepted' : rec.strategy.status}
                      label={`Stratégie ${rec.strategy.version || 'v1'}`}
                    />
                  ) : null}
                </div>
                {joinMeta(rec.location) ? <p className="rc-muted">{rec.location}</p> : null}
              </div>
              <div className="rc-row">
                {(rec.strategy?.channels || []).map((ch) => (
                  <span key={ch.name || ch} className="rc-pill">{ch.name || ch}</span>
                ))}
              </div>
            </div>

            {rec.posting?.summary ? (
              <p style={{ marginTop: 'var(--space-3)' }}>{rec.posting.summary}</p>
            ) : null}
            {rec.posting?.status === 'waiting' && rec.posting.content ? (
              <div className="rc-stack-sm" style={{ marginTop: 'var(--space-3)' }}>
                {[
                  ['Intitulé', rec.posting.content.title],
                  ['Missions', rec.posting.content.responsibilities],
                  ['Profil', rec.posting.content.profile],
                  ['Conditions', rec.posting.content.terms],
                ].filter(([, v]) => v).map(([k, v]) => (
                  <p key={k}><strong>{k} :</strong> {v}</p>
                ))}
              </div>
            ) : null}

            {rec.posting?.status === 'waiting' ? (
              <div
                className="rc-stack-sm"
                style={{
                  marginTop: 'var(--space-4)',
                  paddingTop: 'var(--space-4)',
                  borderTop: '1px solid var(--border)',
                }}
              >
                <strong>Validation de l&apos;offre</strong>
                <input
                  type="text"
                  className="rc-input-inline"
                  placeholder="Commentaire DRH (obligatoire pour renvoyer l'offre)..."
                  value={comments[`post-${rec.id}`] ?? ''}
                  onChange={(e) =>
                    setComments((prev) => ({ ...prev, [`post-${rec.id}`]: e.target.value }))
                  }
                />
                <div className="rc-row">
                  <Button
                    variant="primary"
                    size="sm"
                    icon={CheckCircle2}
                    onClick={() => handleReviewPosting(rec.id, 'approve')}
                  >
                    Accepter l&apos;offre
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={Undo2}
                    onClick={() => handleReviewPosting(rec.id, 'return')}
                  >
                    Renvoyer avec commentaire
                  </Button>
                </div>
              </div>
            ) : null}

            {rec.strategy?.status === 'waiting' ? (
              <div
                className="rc-stack-sm"
                style={{
                  marginTop: 'var(--space-4)',
                  paddingTop: 'var(--space-4)',
                  borderTop: '1px solid var(--border)',
                }}
              >
                <strong>Validation de la stratégie de recherche</strong>
                {rec.strategy.summary ? <p className="rc-muted">{rec.strategy.summary}</p> : null}
                <input
                  type="text"
                  className="rc-input-inline"
                  placeholder="Commentaire DRH (obligatoire pour renvoyer la stratégie)..."
                  value={comments[`strat-${rec.id}`] ?? ''}
                  onChange={(e) =>
                    setComments((prev) => ({ ...prev, [`strat-${rec.id}`]: e.target.value }))
                  }
                />
                <div className="rc-row">
                  <Button
                    variant="primary"
                    size="sm"
                    icon={CheckCircle2}
                    onClick={() => handleReviewStrategy(rec.id, 'approve')}
                  >
                    Accepter la stratégie
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={Undo2}
                    onClick={() => handleReviewStrategy(rec.id, 'return')}
                  >
                    Renvoyer avec commentaire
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
