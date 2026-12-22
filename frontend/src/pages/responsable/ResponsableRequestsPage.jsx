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
import { demo } from '../../services/agentApi.js';
import { RequestThread } from '../../components/request/RequestThread.jsx';
import './ResponsableRequestsPage.css';
import { RequestDetails } from '../../components/request/RequestDetails.jsx';
import { RequestEditForm } from '../../components/agent/ManagerRequestForm.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { ListToolbar, Pager } from '../../components/list/ListToolbar.jsx';
import { useListControls } from '../../components/list/useListControls.js';

const statusOf = (r) => r.backendStatus || r.status;
const byDate = (a, b) => String(b.updatedAt || b.createdAt || '').localeCompare(String(a.updatedAt || a.createdAt || ''));
const FILTERS = {
  toutes: { label: 'Toutes', test: () => true },
  'a-modifier': { label: 'À modifier', test: (r) => ['returned', 'draft'].includes(statusOf(r)) },
  'en-attente': { label: 'En attente DRH', test: (r) => ['submitted', 'waiting'].includes(statusOf(r)) },
  approuvees: { label: 'Approuvées', test: (r) => ['approved', 'progress', 'accepted'].includes(statusOf(r)) },
  terminees: { label: 'Clôturées ou refusées', test: (r) => ['closed', 'rejected', 'cancelled'].includes(statusOf(r)) },
};
const SORTS = {
  recentes: { label: 'Plus récentes', compare: byDate },
  anciennes: { label: 'Plus anciennes', compare: (a, b) => byDate(b, a) },
  titre: { label: 'Titre (A → Z)', compare: (a, b) => String(a.title).localeCompare(String(b.title), 'fr') },
};
const searchText = (r) => [r.title, r.department, r.location].filter(Boolean).join(' ');

// Requests are created through the AI assistant (no creation form on this page).
export default function ResponsableRequestsPage() {
  const { user } = useAuth();
  const { t, tr } = useI18n();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [resubmitNotes, setResubmitNotes] = useState({});

  const [editing, setEditing] = useState(null);
  const controls = useListControls(recruitments, { filters: FILTERS, sorts: SORTS, search: searchText });

  async function handleResubmit(rec) {
    const updatedJustification = resubmitNotes[rec.id]?.trim() || rec.justification;
    try {
      await resubmitRecruitmentRequest({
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
      {editing ? (
        <RequestEditForm rec={editing} onClose={() => setEditing(null)}
          onSubmitted={() => {
            setEditing(null);
            showToast({ message: 'Demande envoyée à la DRH. Elle est maintenant en attente de validation.', tone: 'success' });
          }} />
      ) : null}
      <div className="rc-stack">
        <div className="rc-row-between">
          <h2 className="rc-req-list-title">{t('requests.recordedListTitle', { count: recruitments.length })}</h2>
        </div>
        <ListToolbar controls={controls} filters={FILTERS} sorts={SORTS} noun="demande(s)"
          placeholder="Rechercher une demande (poste, lieu…)" />
        {controls.count === 0 ? (
          <EmptyState title={recruitments.length ? 'Aucune demande ne correspond' : 'Aucune demande'}
            description={recruitments.length ? 'Modifiez la recherche ou effacez les filtres.'
              : 'Créez votre première demande avec l’assistant IA.'} />
        ) : null}

        {controls.visible.map((rec, idx) => (
          <Reveal key={rec.id} delay={Math.min(idx * 55, 220)}>
          <Card
            className={`rc-req-item ${rec.status === 'returned' ? 'rc-req-item--returned' : ''}`.trim()}
          >
            <div className="rc-row-between">
              <div className="rc-stack-sm">
                <div className="rc-row">
                  <h2>{rec.title}</h2>
                  {rec.backendStatus === 'draft'
                    ? <StatusBadge status="progress" label="Brouillon — pas encore envoyé à la DRH" />
                    : <StatusBadge status={rec.status} />}
                </div>
                <p className="rc-muted">
                  {joinMeta(
                    demo ? displayRef(rec.id) : '',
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

            {demo ? <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p> : <RequestDetails rec={rec} />}

            <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
              {rec.skills.map((s) => (
                <span key={s.name} className="rc-pill">
                  {s.name} ({tr(SKILL_TIER_KEYS[s.tier] || s.level || s.tier)})
                </span>
              ))}
            </div>

            {!demo && (rec.backendStatus === 'returned' || rec.backendStatus === 'draft') ? (
              <div className={`rc-alert ${rec.backendStatus === 'returned' ? 'rc-alert--warning' : 'rc-alert--info'}`}
                style={{ marginTop: 'var(--space-4)', alignItems: 'center', flexWrap: 'wrap', gap: 'var(--space-3)' }}>
                <span style={{ flex: 1, minWidth: 220 }}>
                  {rec.backendStatus === 'returned'
                    ? <><strong>La DRH demande des modifications :</strong> {rec.returnReason || 'voir les échanges ci-dessous.'}</>
                    : 'Ce brouillon n’est pas encore envoyé à la DRH.'}
                </span>
                <Button variant="primary" size="sm" icon={RotateCcw} onClick={() => setEditing(rec)}>
                  {rec.backendStatus === 'returned' ? 'Modifier et renvoyer à la DRH' : 'Compléter et envoyer'}
                </Button>
              </div>
            ) : null}
            {demo && rec.status === 'returned' ? (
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
            {!demo ? <RequestThread recId={rec.id} placeholder="Répondre à la DRH…" /> : null}
          </Card>
          </Reveal>
        ))}
        <Pager controls={controls} />
      </div>
    </div>
  );
}
