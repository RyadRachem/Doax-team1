import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  CheckSquare,
  FileText,
  HelpCircle,
  History,
  Search,
  Sparkles,
  UserCheck,
  XCircle,
} from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { APPLICATION_STAGES, REJECTION_REASON_CODES } from '../../config/workflow.js';
import { highlightSegments } from '../../services/assistant/core.js';
import {
  answerCandidateGapQuestion,
  invokeAiWithResilience,
  screenCandidatesByQuery,
} from '../../services/challengeEngine.js';
import {
  bulkRejectCandidates,
  bulkShortlistCandidates,
  rejectCandidate,
  shortlistCandidate,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';
import { guardSubmit } from '../../components/guardSubmit.js';
import { CvEvidenceSearch } from '../../components/recruiter/CvEvidenceSearch.jsx';
import { demo } from '../../services/agentApi.js';

function HighlightedText({ text, keywords }) {
  const segments = highlightSegments(text || '', keywords || []);
  return (
    <>
      {segments.map((seg, idx) =>
        seg.hit ? (
          <mark
            key={`${seg.text}-${idx}`}
            style={{ background: 'var(--purple-100)', padding: '0 2px', borderRadius: 3 }}
          >
            {seg.text}
          </mark>
        ) : (
          <span key={`${seg.text}-${idx}`}>{seg.text}</span>
        ),
      )}
    </>
  );
}

export default function RecruteurApplicationsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { candidates, recruitments } = useRecruitmentStore();
  const [params] = useSearchParams();

  const [search, setSearch] = useState('');
  const [stageFilter, setStageFilter] = useState('all');
  const [selectedId, setSelectedId] = useState(candidates[0]?.id ?? '');
  const [checkedIds, setCheckedIds] = useState([]);

  const [shortlistNote, setShortlistNote] = useState('');
  const [rejectCode, setRejectCode] = useState(REJECTION_REASON_CODES[0].code);
  const [rejectReason, setRejectReason] = useState('');

  const [bulkJustification, setBulkJustification] = useState('');
  const [bulkRejectCode, setBulkRejectCode] = useState(REJECTION_REASON_CODES[0].code);
  const [bulkRejectReason, setBulkRejectReason] = useState('');

  const [gapQuestion, setGapQuestion] = useState('');
  const [gapAnswer, setGapAnswer] = useState('');
  const [gapLoading, setGapLoading] = useState(false);
  const [gapError, setGapError] = useState('');

  const screened = useMemo(() => {
    const base = screenCandidatesByQuery({
      query: search,
      candidates,
      recruitments,
    });
    if (stageFilter === 'all') return base;
    return base.filter((item) => item.candidate.stage === stageFilter);
  }, [search, stageFilter, candidates, recruitments]);

  const activeEntry =
    screened.find((item) => item.candidate.id === selectedId) ?? screened[0] ?? null;
  const activeCand = activeEntry?.candidate ?? null;
  const activeRec = activeEntry?.recruitment ?? null;
  const activeUnscored = !demo && Boolean(activeCand) && !(activeCand.evidence || []).length;

  const queryKeywords = useMemo(
    () =>
      search
        .split(/[^a-zàâçéèêëîïôûùüÿñæœ0-9]+/i)
        .filter((t) => t.length >= 2),
    [search],
  );

  function toggleChecked(id) {
    setCheckedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleShortlist(cand) {
    const justification =
      shortlistNote.trim() ||
      activeEntry?.matchExplanation ||
      'Preuves vérifiées conformes aux critères indispensables de la grille.';
    try {
      await shortlistCandidate({
        candidateId: cand.id,
        justification,
        actor: user || 'Inès Mansouri',
      });
      setShortlistNote('');
      showToast({
        message: `${cand.name} présélectionné(e) avec justification et historique enregistrés.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  async function handleReject(cand) {
    if (!rejectReason.trim()) {
      showToast({
        message: 'Un motif de rejet explicite est obligatoire pour écarter une candidature.',
        tone: 'error',
      });
      return;
    }
    try {
      await rejectCandidate({
        candidateId: cand.id,
        rejectionCode: rejectCode,
        rejectionReason: rejectReason.trim(),
        actor: user || 'Inès Mansouri',
      });
      setRejectReason('');
      showToast({
        message: `Candidature de ${cand.name} écartée avec motif confirmé et tracé.`,
        tone: 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action impossible.', tone: 'error' });
    }
  }

  async function handleBulkShortlist() {
    if (checkedIds.length === 0) return;
    if (!bulkJustification.trim()) {
      showToast({
        message: 'Veuillez saisir une justification pour la présélection groupée.',
        tone: 'error',
      });
      return;
    }
    try {
      const res = await bulkShortlistCandidates({
        candidateIds: checkedIds,
        justification: bulkJustification.trim(),
        actor: user || 'Inès Mansouri',
      });
      setCheckedIds([]);
      setBulkJustification('');
      showToast({
        message: `${res.count} candidature(s) présélectionnée(s) : ${res.names.join(', ')}.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Présélection groupée impossible.', tone: 'error' });
    }
  }

  async function handleBulkReject() {
    if (checkedIds.length === 0) return;
    if (!bulkRejectReason.trim()) {
      showToast({
        message: 'Un motif de rejet explicite est obligatoire pour chaque rejet groupé.',
        tone: 'error',
      });
      return;
    }
    try {
      const res = await bulkRejectCandidates({
        candidateIds: checkedIds,
        rejectionCode: bulkRejectCode,
        rejectionReason: bulkRejectReason.trim(),
        actor: user || 'Inès Mansouri',
      });
      setCheckedIds([]);
      setBulkRejectReason('');
      showToast({
        message: `${res.count} candidature(s) écartée(s) avec motif enregistré.`,
        tone: 'info',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Rejet groupé impossible.', tone: 'error' });
    }
  }

  async function handleAskGapQuestion(e) {
    if (e) e.preventDefault();
    if (!activeCand) return;
    setGapLoading(true);
    setGapError('');
    const res = await invokeAiWithResilience(
      () =>
        answerCandidateGapQuestion({
          candidate: activeCand,
          recruitment: activeRec,
          question: gapQuestion || 'Pourquoi ce candidat est-il absent ou présente-t-il des écarts ?',
        }),
      { validate: (text) => typeof text === 'string' && text.length > 0 },
    );
    setGapLoading(false);
    if (!res.ok) {
      setGapError(res.error.message);
      return;
    }
    setGapAnswer(res.data);
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Candidatures &amp; Screening par preuves</h1>
          <p className="rc-page-header__subtitle">
            Recherche en langage naturel, extraction de preuves par compétence, passages surlignés et actions groupées tracées.
          </p>
        </div>
      </div>

      {!demo ? <CvEvidenceSearch recruitments={recruitments} candidates={candidates} initialJobId={params.get('id') || ''} /> : null}

      <div className="rc-toolbar">
        <div className="rc-toolbar__filters" style={{ flex: 1 }}>
          <div className="rc-row" style={{ flex: 1, minWidth: 280 }}>
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              className="rc-input-inline"
              style={{ flex: 1 }}
              placeholder="Recherche naturelle : ex. SQL Power BI Alger, gestion objections..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            className="rc-select-inline"
            value={stageFilter}
            onChange={(e) => setStageFilter(e.target.value)}
          >
            <option value="all">Tous les statuts</option>
            <option value="received">Reçues</option>
            <option value="incomplete">Dossiers incomplets</option>
            <option value="review">En cours d&apos;examen</option>
            <option value="shortlisted">Présélectionnées</option>
            <option value="interview">En entretien</option>
            <option value="finalist">Finalistes</option>
            <option value="rejected">Écartées</option>
          </select>
        </div>
        <span className="rc-muted">
          {screened.length} candidature(s) · classées par preuves vérifiées
        </span>
      </div>

      {checkedIds.length > 0 ? (
        <Card style={{ marginBottom: 'var(--space-4)', borderColor: 'var(--purple-200)' }}>
          <div className="rc-stack-sm">
            <div className="rc-row-between">
              <strong className="rc-row" style={{ gap: 8 }}>
                <CheckSquare size={16} aria-hidden="true" />
                Actions groupées ({checkedIds.length} sélectionnée(s))
              </strong>
              <Button variant="ghost" size="sm" onClick={() => setCheckedIds([])}>
                Tout désélectionner
              </Button>
            </div>
            <div className="rc-split-grid">
              <div className="rc-row">
                <input
                  type="text"
                  className="rc-input-inline"
                  style={{ flex: 1 }}
                  placeholder="Justification commune de présélection..."
                  value={bulkJustification}
                  onChange={(e) => setBulkJustification(e.target.value)}
                />
                <Button variant="primary" size="sm" icon={UserCheck} onClick={handleBulkShortlist}>
                  Présélectionner le lot
                </Button>
              </div>
              <div className="rc-row">
                <select
                  className="rc-select-inline"
                  value={bulkRejectCode}
                  onChange={(e) => setBulkRejectCode(e.target.value)}
                >
                  {REJECTION_REASON_CODES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  className="rc-input-inline"
                  style={{ flex: 1 }}
                  placeholder="Motif confirmé obligatoire..."
                  value={bulkRejectReason}
                  onChange={(e) => setBulkRejectReason(e.target.value)}
                />
                <Button variant="danger" size="sm" icon={XCircle} onClick={handleBulkReject}>
                  Écarter le lot
                </Button>
              </div>
            </div>
          </div>
        </Card>
      ) : null}

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-3)' }}>Liste des candidats</h2>
          {screened.length === 0 ? (
            <p className="rc-muted">Aucune candidature ne correspond à votre recherche.</p>
          ) : (
            <div className="rc-stack-sm">
              {screened.map(({ candidate: cand, recruitment: rec, verifiedScore, missingMustHaves, matchExplanation }) => {
                const badge = APPLICATION_STAGES[cand.stage] ?? APPLICATION_STAGES.review;
                // Live: without an imported CV profile there is nothing to score; that is not "no evidence".
                const unscored = !demo && !(cand.evidence || []).length;
                const isSelected = activeCand?.id === cand.id;
                const isChecked = checkedIds.includes(cand.id);
                return (
                  <div
                    key={cand.id}
                    style={{
                      display: 'flex',
                      gap: 'var(--space-2)',
                      alignItems: 'flex-start',
                      padding: 'var(--space-3)',
                      borderRadius: 'var(--radius)',
                      border: `1px solid ${isSelected ? 'var(--navy-900)' : 'var(--border)'}`,
                      background: isSelected ? 'var(--lavender-100)' : 'var(--surface)',
                    }}
                  >
                    <input
                      type="checkbox"
                      aria-label={`Sélectionner ${cand.name}`}
                      checked={isChecked}
                      onChange={() => toggleChecked(cand.id)}
                      style={{ marginTop: 4 }}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(cand.id);
                        setGapAnswer('');
                        setGapError('');
                      }}
                      style={{
                        flex: 1,
                        textAlign: 'left',
                        background: 'transparent',
                        border: 'none',
                        padding: 0,
                        cursor: 'pointer',
                      }}
                    >
                      <div className="rc-row-between">
                        <strong>{cand.name}</strong>
                        <StatusBadge status={badge.badge} label={badge.label} />
                      </div>
                      <div className="rc-muted" style={{ marginTop: 4, fontSize: 12 }}>
                        {[demo ? cand.recruitmentId : rec?.title, cand.city].filter(Boolean).join(' · ')} ·{' '}
                        {unscored
                          ? 'Preuves : utilisez la recherche intelligente dans les CV'
                          : `Score preuves ${verifiedScore} · ${missingMustHaves.length > 0
                            ? `${missingMustHaves.length} indispensable(s) non prouvé(s)`
                            : 'Indispensables couverts'}`}
                      </div>
                      {unscored ? null : (
                        <div className="rc-muted" style={{ marginTop: 2, fontSize: 12 }}>
                          {matchExplanation}
                        </div>
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </Card>

        <Card>
          {activeCand ? (
            <div className="rc-stack">
              <div className="rc-row-between">
                <div>
                  <div className="rc-row">
                    <FileText size={20} aria-hidden="true" />
                    <h2>Visionneuse CV — {activeCand.name}</h2>
                  </div>
                  <p className="rc-muted">
                    {[activeRec?.title, activeCand.email, activeCand.phone].filter(Boolean).join(' · ')}
                  </p>
                </div>
                {activeUnscored ? null : <span className="rc-pill">Preuves vérifiées : {activeEntry.verifiedScore}</span>}
              </div>

              <div
                style={{
                  padding: 'var(--space-4)',
                  background: 'var(--bg)',
                  borderRadius: 'var(--radius)',
                  border: '1px solid var(--border)',
                }}
              >
                <div className="rc-muted" style={{ fontSize: 12, marginBottom: 4 }}>
                  {demo ? 'Extrait vérifié du dossier (Page 1 · Expérience & Projets)' : 'Compétences relevées dans le CV importé'}
                </div>
                <p>
                  <HighlightedText text={activeCand.cvSummary} keywords={queryKeywords} />
                </p>
              </div>

              <div>
                <div className="rc-row-between" style={{ marginBottom: 'var(--space-2)' }}>
                  <p className="rc-kpi__label">Preuves extraites par compétence requise :</p>
                  <span className="rc-pill">
                    <Sparkles size={12} aria-hidden="true" /> {demo ? 'Extraction IA — à vérifier' : 'Issu de l’import du CV — à vérifier'}
                  </span>
                </div>
                <div className="rc-stack-sm">
                  {activeUnscored ? (
                    <p className="rc-muted">
                      Aucun profil extrait n’a encore été importé pour ce CV : cela ne signifie pas que les compétences sont absentes.
                      Utilisez la recherche intelligente dans les CV ci-dessus pour voir les passages cités.
                    </p>
                  ) : null}
                  {activeUnscored ? null : activeEntry.criteria.map((crit) => (
                    <div
                      key={crit.skill}
                      style={{
                        padding: 'var(--space-3)',
                        border: '1px solid var(--border)',
                        borderRadius: 'var(--radius)',
                        background: 'var(--surface)',
                      }}
                    >
                      <div className="rc-row-between">
                        <strong>
                          {crit.skill}{' '}
                          <span className="rc-muted" style={{ fontWeight: 400, fontSize: 12 }}>
                            ({crit.requiredLevel})
                          </span>
                        </strong>
                        <StatusBadge
                          status={
                            crit.rank >= 3
                              ? 'accepted'
                              : crit.rank === 2
                                ? 'waiting'
                                : 'rejected'
                          }
                          label={crit.evidenceLevel}
                        />
                      </div>
                      <p style={{ marginTop: 6, fontSize: 13 }}>
                        « <HighlightedText text={crit.passage} keywords={[crit.skill, ...queryKeywords]} /> »
                      </p>
                      <div className="rc-muted" style={{ fontSize: 12, marginTop: 2 }}>
                        Référence : {crit.pageRef}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {demo ? (
              <div
                style={{
                  padding: 'var(--space-3)',
                  borderRadius: 'var(--radius)',
                  background: 'var(--purple-100)',
                  border: '1px solid var(--purple-200)',
                }}
              >
                <div className="rc-row" style={{ gap: 6, marginBottom: 6 }}>
                  <HelpCircle size={16} aria-hidden="true" />
                  <strong style={{ fontSize: 13 }}>
                    Interroger l&apos;assistant sur les écarts / absences
                  </strong>
                </div>
                <form className="rc-row" onSubmit={guardSubmit(handleAskGapQuestion)}>
                  <input
                    type="text"
                    className="rc-input-inline"
                    style={{ flex: 1 }}
                    placeholder="Ex: Pourquoi ce candidat est-il absent ou écarté ?"
                    value={gapQuestion}
                    onChange={(e) => setGapQuestion(e.target.value)}
                  />
                  <Button type="submit" variant="secondary" size="sm" loading={gapLoading}>
                    Expliquer
                  </Button>
                </form>
                {gapError ? (
                  <div className="rc-alert rc-alert--warning" style={{ marginTop: 8 }}>
                    <AlertCircle size={14} aria-hidden="true" />
                    <span>{gapError}</span>
                  </div>
                ) : null}
                {gapAnswer ? (
                  <pre
                    style={{
                      marginTop: 8,
                      whiteSpace: 'pre-wrap',
                      fontFamily: 'inherit',
                      fontSize: 13,
                    }}
                  >
                    {gapAnswer}
                  </pre>
                ) : null}
              </div>
              ) : null}

              {activeCand.stage === 'rejected' && activeCand.rejectionReason ? (
                <div className="rc-alert rc-alert--warning">
                  <span>
                    <strong>Motif enregistré ({activeCand.rejectionCode}) :</strong>{' '}
                    {activeCand.rejectionReason}
                  </span>
                </div>
              ) : (
                <div
                  className="rc-stack-sm"
                  style={{ borderTop: '1px solid var(--border)', paddingTop: 'var(--space-4)' }}
                >
                  <div className="rc-row">
                    <input
                      type="text"
                      className="rc-input-inline"
                      style={{ flex: 1, minWidth: 220 }}
                      placeholder="Justification de présélection (optionnel si pré-remplie)..."
                      value={shortlistNote}
                      onChange={(e) => setShortlistNote(e.target.value)}
                    />
                    <Button
                      variant="primary"
                      icon={UserCheck}
                      onClick={() => handleShortlist(activeCand)}
                    >
                      Présélectionner
                    </Button>
                  </div>
                  <label className="rc-stack-sm" style={{ marginTop: 'var(--space-2)' }}>
                    <span className="rc-kpi__label">
                      Motif confirmé obligatoire en cas d&apos;écartement :
                    </span>
                    <div className="rc-row">
                      <select
                        className="rc-select-inline"
                        value={rejectCode}
                        onChange={(e) => setRejectCode(e.target.value)}
                      >
                        {REJECTION_REASON_CODES.map((c) => (
                          <option key={c.code} value={c.code}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                      <input
                        type="text"
                        className="rc-input-inline"
                        style={{ flex: 1, minWidth: 200 }}
                        placeholder="Ex: Absence de mise en production SQL..."
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                      />
                      <Button
                        variant="danger"
                        icon={XCircle}
                        onClick={() => handleReject(activeCand)}
                      >
                        Écarter
                      </Button>
                    </div>
                  </label>
                </div>
              )}

              <div>
                <div className="rc-row" style={{ gap: 6, marginBottom: 'var(--space-2)' }}>
                  <History size={16} aria-hidden="true" />
                  <p className="rc-kpi__label">Historique conservé du dossier</p>
                </div>
                {(activeCand.history || []).length === 0 ? (
                  <p className="rc-muted">Aucun événement enregistré.</p>
                ) : (
                  <div className="rc-stack-sm">
                    {activeCand.history.map((h) => (
                      <div
                        key={h.id}
                        style={{
                          padding: 'var(--space-2) var(--space-3)',
                          border: '1px solid var(--border)',
                          borderRadius: 'var(--radius)',
                          fontSize: 12,
                        }}
                      >
                        <strong>{h.date}</strong> · {h.actor} · <em>{h.stage}</em> — {h.reason}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <p className="rc-muted">Sélectionnez une candidature pour afficher son CV.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
