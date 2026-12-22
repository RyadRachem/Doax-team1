import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, FileText } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { ProgressTracker } from '../../components/ProgressTracker.jsx';
import { RequestDetails, RequestHistory, RequestVersionDiff } from '../../components/request/RequestDetails.jsx';
import { RequestThread } from '../../components/request/RequestThread.jsx';
import { LiveDecisionPanel } from '../../components/decision/LiveDecisionPanel.jsx';
import { ForbiddenPage } from './ErrorPages.jsx';
import { useAuth } from '../../auth/useAuth.js';
import { ROLES } from '../../config/navConfig.js';
import { APPLICATION_STAGES, INTERVIEW_STATUSES, SKILL_TIER_KEYS, WORKFLOW_STEPS } from '../../config/workflow.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { demo } from '../../services/agentApi.js';
import { displayRef, joinMeta } from '../../utils/displayRef.js';

const DAY = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Africa/Algiers' });
const frDate = (iso) => (iso && /^\d{4}-\d{2}-\d{2}/.test(iso) ? DAY.format(new Date(`${iso.slice(0, 10)}T12:00:00Z`)) : '');

const TABS = [
  { key: 'vue', label: 'Vue générale' },
  { key: 'demande', label: 'Demande' },
  { key: 'offre', label: 'Offre' },
  { key: 'strategie', label: 'Stratégie' },
  { key: 'candidatures', label: 'Candidatures' },
  { key: 'entretiens', label: 'Entretiens' },
  { key: 'evaluations', label: 'Évaluations' },
  { key: 'synthese', label: 'Synthèse' },
  { key: 'decision', label: 'Décision finale' },
  { key: 'discussion', label: 'Discussion' },
  { key: 'historique', label: 'Historique' },
];

// What each role works on. The backend already limits the data itself; this only hides empty, irrelevant tabs.
const ROLE_TABS = {
  [ROLES.RESPONSABLE]: ['vue', 'demande', 'offre', 'strategie', 'candidatures', 'entretiens', 'evaluations', 'synthese', 'decision', 'discussion', 'historique'],
  [ROLES.DRH]: ['vue', 'demande', 'offre', 'strategie', 'candidatures', 'entretiens', 'evaluations', 'synthese', 'decision', 'discussion', 'historique'],
  [ROLES.RECRUTEUR]: ['vue', 'demande', 'offre', 'strategie', 'candidatures', 'entretiens', 'synthese'],
  [ROLES.EVALUATEUR_INTERNE]: ['vue', 'demande', 'candidatures', 'entretiens', 'evaluations', 'synthese'],
  [ROLES.EVALUATEUR_OPERATIONNEL]: ['vue', 'entretiens', 'evaluations'],
};

const STATUS_FR = { none: 'Pas encore rédigée', draft: 'Brouillon', submitted: 'En attente de la DRH', waiting: 'En attente de la DRH', approved: 'Approuvée', accepted: 'Approuvée', returned: 'Renvoyée pour correction', rejected: 'Rejetée' };

function Empty({ children }) {
  return <p className="rc-muted">{children}</p>;
}

function Overview({ rec, candidates, interviews, evaluations }) {
  const step = WORKFLOW_STEPS.find((s) => s.step === Number(rec.currentStep));
  const byStage = candidates.reduce((acc, c) => ({ ...acc, [c.stage]: (acc[c.stage] || 0) + 1 }), {});
  const today = new Date().toISOString().slice(0, 10);
  const upcoming = interviews.filter((i) => i.date >= today && !['cancelled', 'completed'].includes(i.status))
    .sort((a, b) => `${a.date}${a.time}`.localeCompare(`${b.date}${b.time}`)).slice(0, 5);
  const submitted = evaluations.filter((e) => e.status === 'submitted').length;
  return (
    <div className="rc-stack">
      <ProgressTracker rec={rec} />
      <dl className="rc-detail-grid">
        <div><dt>Étape</dt><dd>{step ? `${step.step}. ${step.label}` : '—'}</dd></div>
        <div><dt>Qui agit maintenant</dt><dd>{rec.backendStatus === 'closed' ? 'Recrutement clôturé' : rec.currentActor || '—'}</dd></div>
        <div><dt>Postes</dt><dd>{rec.headcount}{rec.location ? ` · ${rec.location}` : ''}</dd></div>
        <div><dt>Date de prise de poste</dt><dd>{frDate(rec.startDate) || '—'}</dd></div>
        <div><dt>Candidatures</dt><dd>{candidates.length ? Object.entries(byStage).map(([k, n]) => `${n} ${APPLICATION_STAGES[k]?.label?.toLowerCase() || k}`).join(' · ') : 'Aucune'}</dd></div>
        <div><dt>Évaluations rendues</dt><dd>{evaluations.length ? `${submitted} / ${evaluations.length}` : '—'}</dd></div>
      </dl>
      <div>
        <h3>Prochains entretiens</h3>
        {upcoming.length ? (
          <ul>{upcoming.map((i) => <li key={i.id}>{frDate(i.date)} à {i.time} — {i.candidateName || 'Candidat'} ({i.type})</li>)}</ul>
        ) : <Empty>Aucun entretien à venir.</Empty>}
      </div>
    </div>
  );
}

function RequestTab({ rec, role }) {
  if (demo) {
    return (
      <div className="rc-stack-sm">
        <p>{rec.justification}</p>
        {rec.skills.map((s) => (
          <div key={s.name} className="rc-row-between">
            <span><strong>{s.name}</strong> ({SKILL_TIER_KEYS[s.tier] || s.level || s.tier})</span>
            <span className="rc-pill">{s.weight} %</span>
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="rc-stack">
      {[ROLES.DRH, ROLES.RESPONSABLE].includes(role) ? <RequestVersionDiff recId={rec.id} refreshKey={rec.updatedAt} /> : null}
      <RequestDetails rec={rec} />
      {rec.gridVersion ? (
        <div>
          <h3>Grille d’évaluation ({rec.gridVersion}{rec.gridLocked ? ', verrouillée' : ''})</h3>
          <ul>{rec.skills.map((s) => <li key={s.name}>{s.name} — {SKILL_TIER_KEYS[s.tier] || s.tier}{s.weight ? ` · ${s.weight} %` : ''}</li>)}</ul>
        </div>
      ) : null}
    </div>
  );
}

function PostingTab({ posting }) {
  if (!posting || posting.status === 'none') return <Empty>L’offre n’a pas encore été rédigée.</Empty>;
  const c = posting.content;
  return (
    <div className="rc-stack-sm">
      <p><StatusBadge status={posting.status} label={STATUS_FR[posting.status] || posting.status} /> {posting.version}</p>
      <h3>{c.title}</h3>
      {c.responsibilities ? <><strong>Missions</strong><p style={{ whiteSpace: 'pre-wrap' }}>{c.responsibilities}</p></> : null}
      {c.profile ? <><strong>Profil recherché</strong><p style={{ whiteSpace: 'pre-wrap' }}>{c.profile}</p></> : null}
      {c.terms ? <><strong>Conditions</strong><p style={{ whiteSpace: 'pre-wrap' }}>{c.terms}</p></> : null}
      {posting.drhComment ? <p className="rc-alert rc-alert--warning">Commentaire de la DRH : {posting.drhComment}</p> : null}
    </div>
  );
}

function StrategyTab({ strategy }) {
  if (!strategy || strategy.status === 'none') return <Empty>La stratégie de recherche n’a pas encore été rédigée.</Empty>;
  return (
    <div className="rc-stack-sm">
      <p><StatusBadge status={strategy.status} label={STATUS_FR[strategy.status] || strategy.status} /> {strategy.version}</p>
      {strategy.channels.length ? (
        <table className="rc-table"><thead><tr><th>Canal</th><th>Justification</th></tr></thead>
          <tbody>{strategy.channels.map((c) => <tr key={c.name}><td>{c.name}</td><td>{c.justification}</td></tr>)}</tbody></table>
      ) : <Empty>Aucun canal renseigné.</Empty>}
      {strategy.drhComment ? <p className="rc-alert rc-alert--warning">Commentaire de la DRH : {strategy.drhComment}</p> : null}
    </div>
  );
}

function CandidatesTab({ candidates }) {
  if (!candidates.length) return <Empty>Aucune candidature visible pour vous sur ce recrutement.</Empty>;
  return (
    <table className="rc-table">
      <thead><tr><th>Candidat</th><th>Statut</th><th>Reçue le</th><th>Avis du responsable</th></tr></thead>
      <tbody>{candidates.map((c) => {
        const stage = APPLICATION_STAGES[c.stage];
        return (
          <tr key={c.id}>
            <td><strong>{c.name || 'Candidat'}</strong>{c.city ? <span className="rc-muted"> · {c.city}</span> : null}</td>
            <td>{stage ? <StatusBadge status={stage.badge} label={stage.label} size="sm" /> : c.stage}</td>
            <td>{frDate(c.appliedAt)}</td>
            <td>{c.responsableOpinion ? `${c.responsableOpinion.decision}${c.responsableOpinion.comment ? ` — ${c.responsableOpinion.comment}` : ''}` : '—'}</td>
          </tr>
        );
      })}</tbody>
    </table>
  );
}

function InterviewsTab({ interviews }) {
  if (!interviews.length) return <Empty>Aucun entretien planifié.</Empty>;
  const rows = [...interviews].sort((a, b) => `${a.date}${a.time}`.localeCompare(`${b.date}${b.time}`));
  return (
    <table className="rc-table">
      <thead><tr><th>Date</th><th>Candidat</th><th>Type</th><th>Évaluateurs</th><th>Lieu</th><th>Statut</th></tr></thead>
      <tbody>{rows.map((i) => (
        <tr key={i.id}>
          <td>{frDate(i.date)} à {i.time}</td><td>{i.candidateName || 'Candidat'}</td><td>{i.type}</td>
          <td>{i.evaluators.join(', ') || '—'}</td><td>{i.location || '—'}</td><td>{INTERVIEW_STATUSES[i.status]?.label || i.status}</td>
        </tr>
      ))}</tbody>
    </table>
  );
}

function EvaluationsTab({ evaluations }) {
  if (!evaluations.length) return <Empty>Aucune évaluation pour le moment.</Empty>;
  return (
    <div className="rc-stack-sm">
      {evaluations.map((e) => (
        <div key={e.id} className="rc-evidence__card">
          <div className="rc-row-between">
            <strong>{e.candidateName || 'Candidat'} — {e.evaluatorName || 'Évaluateur'}</strong>
            <StatusBadge status={e.status === 'submitted' ? 'accepted' : 'waiting'} label={e.status === 'submitted' ? 'Soumise' : e.status === 'missing' ? 'Non rendue' : 'Brouillon'} size="sm" />
          </div>
          {e.criteria.length ? <ul>{e.criteria.map((c) => <li key={c.name}>{c.name} : {c.score ?? '—'}{c.observation ? ` — ${c.observation}` : ''}</li>)}</ul> : null}
          {e.recommendation ? <p><strong>Recommandation :</strong> {e.recommendation}</p> : null}
          {e.globalComment ? <p className="rc-muted">{e.globalComment}</p> : null}
        </div>
      ))}
    </div>
  );
}

function SummaryTab({ summary }) {
  if (!summary || summary.status === 'none') return <Empty>La synthèse comparative n’a pas encore été rédigée.</Empty>;
  return (
    <div className="rc-stack-sm">
      <p className="rc-muted">{summary.status === 'submitted' ? `Transmise le ${summary.submittedAt}` : `Brouillon mis à jour le ${summary.compiledAt}`}</p>
      <p style={{ whiteSpace: 'pre-wrap' }}>{summary.notes || '—'}</p>
    </div>
  );
}

export default function RecruitmentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { user } = useAuth();
  const { recruitments, candidates, interviews, evaluations } = useRecruitmentStore();

  const rec = recruitments.find((r) => r.id === id);

  if (!rec) {
    return (
      <Card>
        <EmptyState
          icon={FileText}
          title="Dossier introuvable"
          description="Ce recrutement n’existe pas ou ne vous est pas accessible."
          action={<Button variant="primary" onClick={() => navigate(-1)}>Retour</Button>}
        />
      </Card>
    );
  }

  const role = user?.role;
  const allRecInterviews = interviews.filter((i) => i.recruitmentId === rec.id);
  const isOperational = role === ROLES.EVALUATEUR_OPERATIONNEL;
  const recInterviews = isOperational
    ? allRecInterviews.filter((i) => !user?.name || i.evaluators.includes(user.name))
    : allRecInterviews;
  if (isOperational && recInterviews.length === 0) return <ForbiddenPage />;

  const seen = new Set(recInterviews.map((i) => i.candidateId));
  const recCandidates = candidates.filter((c) => c.recruitmentId === rec.id && (!isOperational || seen.has(c.id)));
  const recEvaluations = (evaluations || []).filter((e) => e.recruitmentId === rec.id);
  const finalists = recCandidates.filter((c) => !['rejected', 'withdrawn', 'incomplete'].includes(c.stage));

  const allowed = ROLE_TABS[role] || ['vue'];
  const tabs = TABS.filter((t) => allowed.includes(t.key));
  const tab = tabs.some((t) => t.key === params.get('onglet')) ? params.get('onglet') : 'vue';

  const content = {
    vue: <Overview rec={rec} candidates={recCandidates} interviews={recInterviews} evaluations={recEvaluations} />,
    demande: <RequestTab rec={rec} role={role} />,
    offre: <PostingTab posting={rec.posting} />,
    strategie: <StrategyTab strategy={rec.strategy} />,
    candidatures: <CandidatesTab candidates={recCandidates} />,
    entretiens: <InterviewsTab interviews={recInterviews} />,
    evaluations: <EvaluationsTab evaluations={recEvaluations} />,
    synthese: <SummaryTab summary={rec.summary} />,
    decision: demo
      ? <Empty>Statut de la décision : {rec.finalDecision?.status || '—'}</Empty>
      : <LiveDecisionPanel rec={rec} candidates={finalists} role={role} />,
    discussion: demo ? <Empty>Disponible en mode connecté.</Empty>
      : <RequestThread recId={rec.id} title={role === ROLES.DRH ? 'Échanges avec le responsable' : 'Échanges avec la DRH'} />,
    historique: demo ? <Empty>Disponible en mode connecté.</Empty> : (
      <div className="rc-stack">
        <dl className="rc-detail-grid">
          <div><dt>Créée le</dt><dd>{frDate(rec.createdAt) || rec.createdAt || '—'}</dd></div>
          <div><dt>Dernière modification</dt><dd>{frDate(rec.updatedAt) || rec.updatedAt || '—'}</dd></div>
          {rec.finalDecision?.recordedAt ? <div><dt>Clôturée le</dt><dd>{rec.finalDecision.recordedAt}</dd></div> : null}
        </dl>
        <RequestHistory recId={rec.id} refreshKey={rec.updatedAt} />
      </div>
    ),
  }[tab];

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <div className="rc-row" style={{ marginBottom: 'var(--space-2)' }}>
            <Button variant="ghost" size="sm" icon={ArrowLeft} onClick={() => navigate(-1)}>Retour</Button>
            {demo ? <span className="rc-pill" title={rec.id}>{displayRef(rec.id)}</span> : null}
            <StatusBadge status={rec.status} />
          </div>
          <h1>{rec.title}</h1>
          <p className="rc-page-header__subtitle">
            {joinMeta(rec.department, rec.location, rec.contractType) || 'Recrutement'}
            {rec.requestedBy ? ` · demandé par ${rec.requestedBy}` : ''}
          </p>
        </div>
      </div>

      <div className="rc-detail-tabs" role="tablist" aria-label="Sections du recrutement">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key}
            className={`rc-detail-tab${tab === t.key ? ' rc-detail-tab--on' : ''}`}
            onClick={() => setParams(t.key === 'vue' ? {} : { onglet: t.key }, { replace: true })}>
            {t.label}
          </button>
        ))}
      </div>

      <Card role="tabpanel" aria-label={tabs.find((t) => t.key === tab)?.label}>{content}</Card>
    </div>
  );
}
