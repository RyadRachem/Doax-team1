import { useState } from 'react';
import { Link } from 'react-router-dom';
import { RotateCcw, Undo2 } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { Reveal } from '../../components/Motion.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { useI18n } from '../../i18n/index.jsx';
import { SKILL_TIER_KEYS } from '../../config/workflow.js';
import { resubmitRecruitmentRequest, useRecruitmentStore } from '../../services/recruitmentService.js';
import { displayRef, joinMeta } from '../../utils/displayRef.js';
import './ResponsableRequestsPage.css';

// Requests are created through the AI assistant (no creation form on this page).
export default function ResponsableRequestsPage() {
  const { user } = useAuth();
  const { t, tr } = useI18n();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [resubmitNotes, setResubmitNotes] = useState({});

  function handleResubmit(rec) {
    const updatedJustification = resubmitNotes[rec.id]?.trim() || rec.justification;
    try {
      resubmitRecruitmentRequest({
        id: rec.id,
        justification: updatedJustification,
        actor: user || 'Nassim Benali',
      });
      showToast({
        message: `Demande ${displayRef(rec.id)} resoumise à la DRH avec vos précisions.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de resoumettre la demande.',
        tone: 'error',
      });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-stack">
        <div className="rc-row-between">
          <h2 className="rc-req-list-title">{t('requests.recordedListTitle', { count: recruitments.length })}</h2>
        </div>

        {recruitments.map((rec, idx) => (
          <Reveal key={rec.id} delay={Math.min(idx * 55, 220)}>
          <Card
            className={`rc-req-item ${rec.status === 'returned' ? 'rc-req-item--returned' : ''}`.trim()}
          >
            <div className="rc-row-between">
              <div className="rc-stack-sm">
                <div className="rc-row">
                  <h2>{rec.title}</h2>
                  <StatusBadge status={rec.status} />
                </div>
                <p className="rc-muted">
                  {joinMeta(
                    displayRef(rec.id),
                    rec.department,
                    rec.location,
                    rec.contractType ? tr(rec.contractType) : '',
                    t('requests.postCount', { count: rec.headcount, plural: rec.headcount > 1 ? 's' : '' }),
                  )}
                </p>
              </div>
              <Link to={`/recrutements/${rec.id}`} className="rc-link">
                {t('common.viewFullFile')}
              </Link>
            </div>

            <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p>

            <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
              {rec.skills.map((s) => (
                <span key={s.name} className="rc-pill">
                  {s.name} ({tr(SKILL_TIER_KEYS[s.tier] || s.level || s.tier)})
                </span>
              ))}
            </div>

            {rec.status === 'returned' ? (
              <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-4)', flexDirection: 'column' }}>
                <div className="rc-row" style={{ gap: 'var(--space-2)' }}>
                  <Undo2 size={18} aria-hidden="true" />
                  <strong>{t('requests.hrReturnLabel')}</strong>
                  <span>{rec.returnReason}</span>
                </div>
                <textarea
                  className="rc-req-textarea"
                  placeholder={t('requests.resubmitPlaceholder')}
                  value={resubmitNotes[rec.id] ?? rec.justification}
                  onChange={(e) =>
                    setResubmitNotes((prev) => ({ ...prev, [rec.id]: e.target.value }))
                  }
                />
                <Button variant="primary" size="sm" icon={RotateCcw} onClick={() => handleResubmit(rec)}>
                  {t('requests.resubmitBtn')}
                </Button>
              </div>
            ) : null}
          </Card>
          </Reveal>
        ))}
      </div>
    </div>
  );
}
