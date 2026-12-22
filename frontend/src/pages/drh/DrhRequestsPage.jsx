import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, ChevronDown, ChevronRight, Undo2, XCircle } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { useToast } from '../../components/useToast.js';
import { ROLES, SKILL_TIER_KEYS } from '../../config/workflow.js';
import { useAuth } from '../../auth/useAuth.js';
import { assignTeam, reviewRecruitmentRequest, useRecruitmentStore } from '../../services/recruitmentService.js';
import { joinMeta } from '../../utils/displayRef.js';
import { demo } from '../../services/agentApi.js';
import { RequestThread } from '../../components/request/RequestThread.jsx';
import { RequestDetails, RequestVersionDiff } from '../../components/request/RequestDetails.jsx';
import { ListToolbar, Pager } from '../../components/list/ListToolbar.jsx';
import { useListControls } from '../../components/list/useListControls.js';

/** A request waits for the DRH while it is submitted (live) or waiting at step 1–2 (demo). */
function isPending(rec) {
  if (rec.backendStatus) return rec.backendStatus === 'submitted';
  return rec.status === 'waiting' && rec.currentStep <= 2;
}

const byDate = (a, b) => String(b.updatedAt || b.createdAt || '').localeCompare(String(a.updatedAt || a.createdAt || ''));
const FILTERS = {
  toutes: { label: 'Toutes', test: () => true },
  'a-traiter': { label: 'Non traitées', test: (r) => isPending(r) },
  traitees: { label: 'Traitées', test: (r) => !isPending(r) },
};
const SORTS = {
  priorite: { label: 'Non traitées d’abord', compare: (a, b) => Number(isPending(b)) - Number(isPending(a)) || byDate(a, b) },
  recentes: { label: 'Plus récentes', compare: byDate },
  anciennes: { label: 'Plus anciennes', compare: (a, b) => byDate(b, a) },
  titre: { label: 'Titre (A → Z)', compare: (a, b) => String(a.title).localeCompare(String(b.title), 'fr') },
};
const searchText = (r) => [r.title, r.requestedBy, r.department, r.location].filter(Boolean).join(' ');

export default function DrhRequestsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments, users = [], assignments = [] } = useRecruitmentStore();
  const [reasons, setReasons] = useState({});
  const [team, setTeam] = useState({});
  const recruiters = users.filter((u) => u.role === ROLES.RECRUTEUR && u.active !== false);
  const evaluators = users.filter((u) => u.role === ROLES.EVALUATEUR_INTERNE && u.active !== false);
  // Pre-selected when there is only one person for the role.
  const teamOf = (rec) => ({
    recruiter: team[rec.id]?.recruiter ?? (recruiters.length === 1 ? recruiters[0].id : ''),
    evaluator: team[rec.id]?.evaluator ?? (evaluators.length === 1 ? evaluators[0].id : ''),
  });
  const setTeamOf = (rec, key, value) => setTeam((prev) => ({ ...prev, [rec.id]: { ...teamOf(rec), [key]: value } }));
  const hasRecruiter = (rec) => assignments.some((a) => a.recruitmentId === rec.id && a.roleCode === 'recruiter' && a.active !== false);
  const nameOf = (id) => users.find((u) => u.id === id)?.name || '';

  async function handleAssign(rec) {
    const picked = teamOf(rec);
    if (!picked.recruiter) {
      showToast({ message: 'Choisissez le recruteur qui recevra ce recrutement.', tone: 'error' });
      return;
    }
    setBusy(`${rec.id}:assign`);
    try {
      await assignTeam({ id: rec.id, recruiterId: picked.recruiter, evaluatorId: picked.evaluator });
      showToast({ message: `Recrutement « ${rec.title} » confié à ${nameOf(picked.recruiter)} : il apparaît dans son espace.`, tone: 'success' });
    } catch (err) {
      showToast({ message: err?.message || 'Affectation impossible.', tone: 'error' });
    } finally {
      setBusy('');
    }
  }

  function renderTeamPicker(rec) {
    const picked = teamOf(rec);
    return (
      <div className="rc-row" style={{ flexWrap: 'wrap', gap: 'var(--space-3)' }}>
        <label className="rc-stack-sm">
          <span className="rc-kpi__label">Recruteur chargé du recrutement *</span>
          <select className="rc-select-inline" value={picked.recruiter} onChange={(e) => setTeamOf(rec, 'recruiter', e.target.value)}>
            <option value="">— Choisir —</option>
            {recruiters.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
        </label>
        <label className="rc-stack-sm">
          <span className="rc-kpi__label">Évaluateur interne</span>
          <select className="rc-select-inline" value={picked.evaluator} onChange={(e) => setTeamOf(rec, 'evaluator', e.target.value)}>
            <option value="">— Plus tard —</option>
            {evaluators.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
        </label>
      </div>
    );
  }
  const [openId, setOpenId] = useState(null);
  const [busy, setBusy] = useState('');

  // Managers' unsent drafts are not for the DRH; pending requests first (default sort).
  const visible = recruitments.filter((r) => r.backendStatus !== 'draft');
  const controls = useListControls(visible, { filters: FILTERS, sorts: SORTS, search: searchText });

  async function handleDecision(rec, decision) {
    const reason = (reasons[rec.id] || '').trim();
    if ((decision === 'return' || decision === 'reject') && !reason) {
      showToast({
        message: 'Un motif explicite est obligatoire pour retourner ou refuser une demande.',
        tone: 'error',
      });
      return;
    }

    const picked = teamOf(rec);
    if (decision === 'approve' && !demo && !picked.recruiter) {
      showToast({ message: 'Choisissez le recruteur qui recevra ce recrutement avant d’approuver.', tone: 'error' });
      return;
    }

    setBusy(`${rec.id}:${decision}`);
    try {
      await reviewRecruitmentRequest({ id: rec.id, decision, reason, actor: user });  // confirmed by the server
      setReasons((prev) => ({ ...prev, [rec.id]: '' }));
      if (decision === 'approve' && !demo) {
        try {
          await assignTeam({ id: rec.id, recruiterId: picked.recruiter, evaluatorId: picked.evaluator });
        } catch (err) {
          showToast({ message: `Demande approuvée, mais l’affectation a échoué : ${err?.message || 'erreur'}. Utilisez « Affecter » sur la demande.`, tone: 'error' });
          return;
        }
      }
      showToast({
        message:
          decision === 'approve'
            ? (demo ? `Demande « ${rec.title} » approuvée : le recrutement est lancé, le responsable est notifié.`
              : `Demande « ${rec.title} » approuvée et confiée à ${nameOf(picked.recruiter)} : le recrutement apparaît dans son espace.`)
            : decision === 'return'
              ? `Modifications demandées au responsable pour « ${rec.title} ».`
              : `Demande « ${rec.title} » refusée. Le responsable est notifié.`,
        tone: decision === 'approve' ? 'success' : 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible sur cette demande.', tone: 'error' });
    } finally {
      setBusy('');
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
          <ListToolbar controls={controls} filters={FILTERS} sorts={SORTS} noun="demande(s)"
            placeholder="Rechercher une demande (poste, responsable…)" />
          {controls.count === 0 ? (
            <EmptyState title="Aucune demande ne correspond" description="Modifiez la recherche ou effacez les filtres." />
          ) : null}
          {controls.visible.map((rec) => {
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
                    {demo ? (rec.justification ? <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p> : null) : (
                      <>
                        <RequestVersionDiff recId={rec.id} refreshKey={rec.updatedAt} />
                        <RequestDetails rec={rec} />
                        <Link to={`/recrutements/${rec.id}`} className="rc-link">Ouvrir le dossier complet</Link>
                      </>
                    )}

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
                        {!demo ? renderTeamPicker(rec) : null}
                        <input
                          type="text"
                          className="rc-input-inline"
                          placeholder="Modifications attendues ou motif du refus (obligatoire pour ces deux actions)…"
                          aria-label="Modifications attendues ou motif du refus"
                          value={reasons[rec.id] ?? ''}
                          onChange={(e) => setReasons((prev) => ({ ...prev, [rec.id]: e.target.value }))}
                        />
                        <div className="rc-row">
                          <Button variant="primary" size="sm" icon={CheckCircle2} disabled={Boolean(busy)}
                            loading={busy === `${rec.id}:approve`} onClick={() => handleDecision(rec, 'approve')}>
                            Approuver et lancer
                          </Button>
                          <Button variant="secondary" size="sm" icon={Undo2} disabled={Boolean(busy)}
                            loading={busy === `${rec.id}:return`} onClick={() => handleDecision(rec, 'return')}>
                            Demander des modifications
                          </Button>
                          <Button variant="danger" size="sm" icon={XCircle} disabled={Boolean(busy)}
                            loading={busy === `${rec.id}:reject`} onClick={() => handleDecision(rec, 'reject')}>
                            Refuser
                          </Button>
                        </div>
                      </div>
                    ) : null}
                    {!demo && rec.backendStatus === 'approved' && !hasRecruiter(rec) ? (
                      <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-4)', flexDirection: 'column', alignItems: 'stretch' }}>
                        <strong>Aucun recruteur n’est affecté : ce recrutement n’apparaît encore chez personne.</strong>
                        {renderTeamPicker(rec)}
                        <div>
                          <Button variant="primary" size="sm" disabled={Boolean(busy)} loading={busy === `${rec.id}:assign`}
                            onClick={() => handleAssign(rec)}>Affecter</Button>
                        </div>
                      </div>
                    ) : null}
                    {!demo ? (
                      <RequestThread recId={rec.id} title="Questions et échanges avec le responsable"
                        placeholder="Poser une question au responsable…" />
                    ) : null}
                  </>
                ) : null}
              </Card>
            );
          })}
          <Pager controls={controls} />
        </div>
      )}
    </div>
  );
}
