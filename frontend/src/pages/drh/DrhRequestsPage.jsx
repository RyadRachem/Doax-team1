import { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronRight, Undo2, XCircle } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { useToast } from '../../components/useToast.js';
import { SKILL_TIER_KEYS } from '../../config/workflow.js';
import { useAuth } from '../../auth/useAuth.js';
import { reviewRecruitmentRequest, useRecruitmentStore } from '../../services/recruitmentService.js';
import { joinMeta } from '../../utils/displayRef.js';

/** A request waits for the DRH while it is submitted (live) or waiting at step 1–2 (demo). */
function isPending(rec) {
  if (rec.backendStatus) return rec.backendStatus === 'submitted';
  return rec.status === 'waiting' && rec.currentStep <= 2;
}

export default function DrhRequestsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [reasons, setReasons] = useState({});
  const [openId, setOpenId] = useState(null);

  // Managers' unsent drafts are not for the DRH; pending requests first.
  const visible = recruitments
    .filter((r) => r.backendStatus !== 'draft')
    .sort((a, b) => Number(isPending(b)) - Number(isPending(a)));

  function handleDecision(rec, decision) {
    const reason = (reasons[rec.id] || '').trim();
    if ((decision === 'return' || decision === 'reject') && !reason) {
      showToast({
        message: 'Un motif explicite est obligatoire pour retourner ou refuser une demande.',
        tone: 'error',
      });
      return;
    }

    try {
      reviewRecruitmentRequest({ id: rec.id, decision, reason, actor: user });
      setReasons((prev) => ({ ...prev, [rec.id]: '' }));
      showToast({
        message:
          decision === 'approve'
            ? `Demande « ${rec.title} » approuvée.`
            : decision === 'return'
              ? `Demande « ${rec.title} » retournée au responsable pour précisions.`
              : `Demande « ${rec.title} » refusée.`,
        tone: decision === 'approve' ? 'success' : 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible sur cette demande.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Demandes de recrutement</h1>
          <p className="rc-page-header__subtitle">
            Cliquez sur une demande non traitée pour l’approuver, la retourner pour précisions ou la refuser.
          </p>
        </div>
      </div>

      {visible.length === 0 ? (
        <EmptyState title="Aucune demande" description="Les demandes envoyées par les responsables apparaîtront ici." />
      ) : (
        <div className="rc-stack">
          {visible.map((rec) => {
            const pending = isPending(rec);
            const open = openId === rec.id;
            const Chevron = open ? ChevronDown : ChevronRight;
            return (
              <Card key={rec.id}>
                <button
                  type="button"
                  className="rc-row-between"
                  aria-expanded={open}
                  onClick={() => setOpenId(open ? null : rec.id)}
                  style={{
                    width: '100%', background: 'none', border: 0, padding: 0, cursor: 'pointer',
                    textAlign: 'left', color: 'inherit', font: 'inherit',
                  }}
                >
                  <div>
                    <div className="rc-row">
                      <Chevron size={18} aria-hidden="true" />
                      <h2>{rec.title}</h2>
                      <StatusBadge
                        status={pending ? 'warning' : 'success'}
                        label={pending ? 'Non traitée' : 'Traitée'}
                      />
                    </div>
                    {joinMeta(rec.requestedBy && `Demandé par ${rec.requestedBy}`, rec.department, rec.contractType) ? (
                      <p className="rc-muted">
                        {joinMeta(rec.requestedBy && `Demandé par ${rec.requestedBy}`, rec.department, rec.contractType)}
                      </p>
                    ) : null}
                  </div>
                </button>

                {open ? (
                  <>
                    {rec.justification ? <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p> : null}

                    {(rec.skills || []).length ? (
                      <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
                        {rec.skills.map((s, idx) => (
                          <span key={`${s.name || 'skill'}-${idx}`} className="rc-pill">
                            {s.name || 'Compétence'} · {SKILL_TIER_KEYS[s.tier] || s.level || 'Non précisée'}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {pending ? (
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
                          aria-label="Motif ou commentaire DRH"
                          value={reasons[rec.id] ?? ''}
                          onChange={(e) => setReasons((prev) => ({ ...prev, [rec.id]: e.target.value }))}
                        />
                        <div className="rc-row">
                          <Button variant="primary" size="sm" icon={CheckCircle2} onClick={() => handleDecision(rec, 'approve')}>
                            Approuver
                          </Button>
                          <Button variant="secondary" size="sm" icon={Undo2} onClick={() => handleDecision(rec, 'return')}>
                            Retourner pour précisions
                          </Button>
                          <Button variant="danger" size="sm" icon={XCircle} onClick={() => handleDecision(rec, 'reject')}>
                            Refuser
                          </Button>
                        </div>
                      </div>
                    ) : null}
                  </>
                ) : null}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
