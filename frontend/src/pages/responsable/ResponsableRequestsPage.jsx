import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, RotateCcw, Undo2, Sparkles, CheckCircle2, Trash2, AlertCircle } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { FormField } from '../../components/FormField.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { REQUEST_REASONS, SKILL_TIER_KEYS } from '../../config/workflow.js';
import {
  SKILL_TIERS,
  analyzeJobRequestDraft,
  invokeAiWithResilience,
  validateJobRequest,
} from '../../services/challengeEngine.js';
import {
  createRecruitmentRequest,
  resubmitRecruitmentRequest,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

export default function ResponsableRequestsPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();

  const [showCreate, setShowCreate] = useState(false);
  const [aiPrompt, setAiPrompt] = useState('');
  const [aiAnswers, setAiAnswers] = useState({
    missions: '',
    responsibilities: '',
    experience: '',
    skills: '',
  });
  const [aiQuestions, setAiQuestions] = useState([]);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState('');
  const [aiGeneratedFlag, setAiGeneratedFlag] = useState(false);
  const [confirmedBeforeSubmit, setConfirmedBeforeSubmit] = useState(false);

  const [title, setTitle] = useState('');
  const [department, setDepartment] = useState(user?.department || 'Direction Commerciale');
  const [location, setLocation] = useState('Alger (Hydra)');
  const [contractType, setContractType] = useState('CDI');
  const [urgency, setUrgency] = useState('Normale');
  const [headcount, setHeadcount] = useState(1);
  const [reasonType, setReasonType] = useState('workload');
  const [reasonDetail, setReasonDetail] = useState('');
  const [justification, setJustification] = useState('');
  const [skillName, setSkillName] = useState('');
  const [skillTier, setSkillTier] = useState('must_have');
  const [skills, setSkills] = useState([
    {
      name: 'Analyse de données métier',
      tier: 'must_have',
      level: SKILL_TIERS.MUST_HAVE,
      weight: 50,
      reason: 'Indispensable dès la prise de poste pour produire les indicateurs hebdomadaires.',
    },
    {
      name: 'Communication transversale',
      tier: 'nice_to_have',
      level: SKILL_TIERS.NICE_TO_HAVE,
      weight: 30,
      reason: 'Facilite la coordination avec la DRH et les équipes opérationnelles.',
    },
    {
      name: 'Processus internes Doxa',
      tier: 'learnable',
      level: SKILL_TIERS.LEARNABLE,
      weight: 20,
      reason: 'Acquis durant les premières semaines d’intégration.',
    },
  ]);

  const [resubmitNotes, setResubmitNotes] = useState({});

  async function handleRunAssistant(e) {
    if (e) e.preventDefault();
    if (!aiPrompt.trim()) {
      setAiError('Décrivez brièvement votre besoin pour lancer l’assistant.');
      return;
    }
    setAiError('');
    setAiLoading(true);
    const res = await invokeAiWithResilience(
      () => analyzeJobRequestDraft({ rawPrompt: aiPrompt, answers: aiAnswers }),
      { validate: (d) => Boolean(d?.draft?.title) },
    );
    setAiLoading(false);

    if (!res.ok) {
      setAiError(res.error.message);
      return;
    }

    const { questions, draft } = res.data;
    setAiQuestions(questions);
    setTitle(draft.title);
    setDepartment(draft.department);
    setLocation(draft.location);
    setContractType(draft.contractType);
    setUrgency(draft.urgency);
    setHeadcount(draft.headcount);
    if (draft.reasonType) setReasonType(draft.reasonType);
    if (draft.reasonDetail) setReasonDetail(draft.reasonDetail);
    setJustification(draft.justification);
    setSkills(draft.skills);
    setAiGeneratedFlag(true);
    setConfirmedBeforeSubmit(false);
    showToast({
      message:
        questions.length > 0
          ? 'Brouillon généré. Répondez aux questions de clarification pour l’affiner.'
          : 'Fiche de poste et compétences classifiées générées — vérifiez avant de soumettre.',
      tone: 'info',
    });
  }

  function handleAddSkill() {
    if (!skillName.trim()) return;
    const tierMap = {
      must_have: SKILL_TIERS.MUST_HAVE,
      nice_to_have: SKILL_TIERS.NICE_TO_HAVE,
      learnable: SKILL_TIERS.LEARNABLE,
    };
    setSkills((prev) => [
      ...prev,
      {
        name: skillName.trim(),
        tier: skillTier,
        level: tierMap[skillTier] || SKILL_TIERS.NICE_TO_HAVE,
        weight: 25,
        reason: 'Ajoutée manuellement par le responsable.',
      },
    ]);
    setSkillName('');
  }

  function handleUpdateSkillTier(idx, nextTier) {
    const tierMap = {
      must_have: SKILL_TIERS.MUST_HAVE,
      nice_to_have: SKILL_TIERS.NICE_TO_HAVE,
      learnable: SKILL_TIERS.LEARNABLE,
    };
    setSkills((prev) =>
      prev.map((s, i) =>
        i === idx ? { ...s, tier: nextTier, level: tierMap[nextTier] || SKILL_TIERS.NICE_TO_HAVE } : s,
      ),
    );
  }

  function handleRemoveSkill(idx) {
    setSkills((prev) => prev.filter((_, i) => i !== idx));
  }

  function handleCreate(e) {
    e.preventDefault();
    const validation = validateJobRequest({
      title,
      justification,
      reasonType,
      reasonDetail,
      skills,
    });
    if (!validation.valid) {
      showToast({
        message: validation.errors[0],
        tone: 'error',
      });
      return;
    }
    if (!confirmedBeforeSubmit) {
      showToast({
        message: 'Veuillez confirmer la relecture de la demande avant soumission à la DRH.',
        tone: 'error',
      });
      return;
    }

    try {
      createRecruitmentRequest({
        title: title.trim(),
        department,
        location,
        contractType,
        urgency,
        headcount,
        reasonType,
        reasonDetail: reasonDetail.trim(),
        justification: justification.trim(),
        skills,
        aiAssisted: aiGeneratedFlag,
        actor: user || 'Nassim Benali',
      });
      setTitle('');
      setReasonDetail('');
      setJustification('');
      setAiPrompt('');
      setAiAnswers({ missions: '', responsibilities: '', experience: '', skills: '' });
      setAiQuestions([]);
      setAiGeneratedFlag(false);
      setConfirmedBeforeSubmit(false);
      setShowCreate(false);
      showToast({
        message: 'Demande de recrutement confirmée et transmise à la DRH pour validation.',
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Erreur lors de la création de la demande.',
        tone: 'error',
      });
    }
  }

  function handleResubmit(rec) {
    const updatedJustification = resubmitNotes[rec.id]?.trim() || rec.justification;
    try {
      resubmitRecruitmentRequest({
        id: rec.id,
        justification: updatedJustification,
        actor: user || 'Nassim Benali',
      });
      showToast({
        message: `Demande ${rec.id} resoumise à la DRH avec vos précisions.`,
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
      <div className="rc-page-header">
        <div>
          <h1>Mes demandes de recrutement</h1>
          <p className="rc-page-header__subtitle">
            Création de besoins avec compétences qualifiées et resoumission après retour DRH.
          </p>
        </div>
        <Button
          variant="primary"
          icon={Plus}
          onClick={() => setShowCreate((prev) => !prev)}
        >
          {showCreate ? 'Fermer le formulaire' : 'Créer une demande'}
        </Button>
      </div>

      {showCreate ? (
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Nouvelle demande de recrutement</h2>

          <div
            style={{
              padding: 'var(--space-4)',
              borderRadius: 'var(--radius)',
              border: '1px solid var(--purple-200)',
              backgroundColor: 'var(--purple-100)',
              marginBottom: 'var(--space-6)',
            }}
          >
            <div className="rc-row-between" style={{ marginBottom: 'var(--space-3)' }}>
              <div className="rc-row" style={{ gap: 8 }}>
                <Sparkles size={18} style={{ color: 'var(--purple-700)' }} aria-hidden="true" />
                <strong>Assistant intelligent de formulation du besoin</strong>
              </div>
              <span className="rc-pill">Suggestion IA — validation humaine requise</span>
            </div>

            <div className="rc-row">
              <input
                type="text"
                className="rc-input-inline"
                style={{ flex: 1, minWidth: 260 }}
                placeholder="Ex: On a besoin d'un profil data pour nos reportings commerciaux..."
                value={aiPrompt}
                onChange={(e) => setAiPrompt(e.target.value)}
              />
              <Button variant="primary" loading={aiLoading} onClick={handleRunAssistant}>
                Analyser et structurer
              </Button>
            </div>

            {aiError ? (
              <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-3)' }}>
                <AlertCircle size={16} aria-hidden="true" />
                <span>{aiError}</span>
              </div>
            ) : null}

            {aiQuestions.length > 0 ? (
              <div className="rc-stack-sm" style={{ marginTop: 'var(--space-3)' }}>
                <strong style={{ fontSize: 13 }}>Questions de clarification :</strong>
                {aiQuestions.map((q) => (
                  <label key={q.id} className="rc-stack-sm">
                    <span className="rc-muted">{q.label}</span>
                    <input
                      type="text"
                      className="rc-input-inline"
                      placeholder={q.placeholder}
                      value={aiAnswers[q.id] || ''}
                      onChange={(e) =>
                        setAiAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                      }
                    />
                  </label>
                ))}
                <div>
                  <Button variant="secondary" size="sm" loading={aiLoading} onClick={handleRunAssistant}>
                    Affiner le brouillon avec mes réponses
                  </Button>
                </div>
              </div>
            ) : null}
          </div>

          {aiGeneratedFlag ? (
            <div className="rc-alert rc-alert--info" style={{ marginBottom: 'var(--space-4)' }}>
              <span>
                Brouillon pré-rempli par l’assistant IA. Tous les champs et niveaux de compétences restent modifiables avant soumission.
              </span>
            </div>
          ) : null}

          <form className="rc-stack" onSubmit={handleCreate}>
            <div className="rc-split-grid">
              <FormField
                id="req-title"
                label="Intitulé du poste"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="ex: Responsable grands comptes B2B"
              />
              <FormField
                id="req-dept"
                label="Direction / Département"
                required
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
              />
              <FormField
                id="req-loc"
                label="Localisation"
                required
                value={location}
                onChange={(e) => setLocation(e.target.value)}
              />
              <FormField id="req-contract" label="Contrat & urgence">
                <div className="rc-row">
                  <select
                    className="rc-select-inline"
                    value={contractType}
                    onChange={(e) => setContractType(e.target.value)}
                  >
                    <option value="CDI">CDI</option>
                    <option value="CDD 12 mois">CDD 12 mois</option>
                    <option value="Stage pré-embauche">Stage pré-embauche</option>
                  </select>
                  <select
                    className="rc-select-inline"
                    value={urgency}
                    onChange={(e) => setUrgency(e.target.value)}
                  >
                    <option value="Haute">Urgence haute</option>
                    <option value="Normale">Urgence normale</option>
                    <option value="Basse">Urgence basse</option>
                  </select>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    className="rc-input-inline"
                    style={{ width: 76 }}
                    value={headcount}
                    onChange={(e) => setHeadcount(e.target.value)}
                    aria-label="Nombre de postes"
                  />
                </div>
              </FormField>
            </div>

            <div className="rc-split-grid">
              <FormField id="req-reason-type" label="Motif de la demande" required>
                <select
                  id="req-reason-type"
                  className="rc-field__input"
                  value={reasonType}
                  onChange={(e) => setReasonType(e.target.value)}
                >
                  {Object.entries(REQUEST_REASONS).map(([key, meta]) => (
                    <option key={key} value={key}>
                      {meta.label}
                    </option>
                  ))}
                </select>
              </FormField>
              <FormField
                id="req-reason-detail"
                label={REQUEST_REASONS[reasonType]?.detailLabel || 'Précisions sur le motif'}
                required
                value={reasonDetail}
                onChange={(e) => setReasonDetail(e.target.value)}
                placeholder={REQUEST_REASONS[reasonType]?.hint || 'Précisez le contexte...'}
              />
            </div>

            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Description du poste &amp; justification *</span>
              <textarea
                className="rc-textarea"
                value={justification}
                onChange={(e) => setJustification(e.target.value)}
                placeholder="Missions, responsabilités, expérience attendue, impact..."
              />
            </label>

            <div className="rc-stack-sm">
              <span className="rc-kpi__label">Compétences qualifiées</span>
              <div className="rc-row">
                <input
                  type="text"
                  className="rc-input-inline"
                  style={{ flex: 1, minWidth: 220 }}
                  placeholder="Nom de la compétence"
                  value={skillName}
                  onChange={(e) => setSkillName(e.target.value)}
                />
                <select
                  className="rc-select-inline"
                  value={skillTier}
                  onChange={(e) => setSkillTier(e.target.value)}
                >
                  <option value="must_have">{SKILL_TIERS.MUST_HAVE}</option>
                  <option value="nice_to_have">{SKILL_TIERS.NICE_TO_HAVE}</option>
                  <option value="learnable">{SKILL_TIERS.LEARNABLE}</option>
                </select>
                <Button variant="secondary" onClick={handleAddSkill}>
                  Ajouter
                </Button>
              </div>
              <div className="rc-stack-sm" style={{ marginTop: 'var(--space-2)' }}>
                {skills.map((s, idx) => (
                  <div
                    key={`${s.name}-${idx}`}
                    className="rc-row-between"
                    style={{
                      padding: 'var(--space-2) var(--space-3)',
                      border: '1px solid var(--border)',
                      borderRadius: 'var(--radius)',
                      background: 'var(--bg)',
                    }}
                  >
                    <div>
                      <strong>{s.name}</strong>
                      {s.reason ? (
                        <div className="rc-muted" style={{ fontSize: 12 }}>
                          Justification : {s.reason}
                        </div>
                      ) : null}
                    </div>
                    <div className="rc-row" style={{ gap: 8 }}>
                      <select
                        className="rc-select-inline"
                        value={s.tier || 'nice_to_have'}
                        aria-label={`Niveau pour ${s.name}`}
                        onChange={(e) => handleUpdateSkillTier(idx, e.target.value)}
                      >
                        <option value="must_have">{SKILL_TIERS.MUST_HAVE}</option>
                        <option value="nice_to_have">{SKILL_TIERS.NICE_TO_HAVE}</option>
                        <option value="learnable">{SKILL_TIERS.LEARNABLE}</option>
                      </select>
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={Trash2}
                        aria-label={`Retirer ${s.name}`}
                        onClick={() => handleRemoveSkill(idx)}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <label className="rc-row" style={{ gap: 8, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={confirmedBeforeSubmit}
                onChange={(e) => setConfirmedBeforeSubmit(e.target.checked)}
              />
              <span>
                Je confirme avoir relu l’intitulé, la fiche de poste et le classement des compétences avant transmission à la DRH.
              </span>
            </label>

            <div className="rc-row">
              <Button type="submit" variant="primary" icon={CheckCircle2}>
                Confirmer et soumettre à la DRH
              </Button>
            </div>
          </form>
        </Card>
      ) : null}

      <div className="rc-stack">
        {recruitments.map((rec) => (
          <Card key={rec.id}>
            <div className="rc-row-between">
              <div className="rc-stack-sm">
                <div className="rc-row">
                  <h2>{rec.title}</h2>
                  <StatusBadge status={rec.status} />
                </div>
                <p className="rc-muted">
                  {rec.id} · {rec.department} · {rec.location} · {rec.contractType} ({rec.headcount} poste)
                </p>
              </div>
              <Link to={`/recrutements/${rec.id}`} className="rc-link">
                Voir le dossier complet
              </Link>
            </div>

            <p style={{ marginTop: 'var(--space-3)' }}>{rec.justification}</p>

            <div className="rc-row" style={{ marginTop: 'var(--space-3)' }}>
              {rec.skills.map((s) => (
                <span key={s.name} className="rc-pill">
                  {s.name} ({SKILL_TIER_KEYS[s.tier] || s.level || s.tier})
                </span>
              ))}
            </div>

            {rec.status === 'returned' ? (
              <div className="rc-alert rc-alert--warning" style={{ marginTop: 'var(--space-4)', flexDirection: 'column' }}>
                <div className="rc-row" style={{ gap: 'var(--space-2)' }}>
                  <Undo2 size={18} aria-hidden="true" />
                  <strong>Retour DRH pour précisions :</strong>
                  <span>{rec.returnReason}</span>
                </div>
                <textarea
                  className="rc-textarea"
                  placeholder="Complétez la justification suite au retour DRH..."
                  value={resubmitNotes[rec.id] ?? rec.justification}
                  onChange={(e) =>
                    setResubmitNotes((prev) => ({ ...prev, [rec.id]: e.target.value }))
                  }
                />
                <Button variant="primary" size="sm" icon={RotateCcw} onClick={() => handleResubmit(rec)}>
                  Resoumettre à la DRH
                </Button>
              </div>
            ) : null}
          </Card>
        ))}
      </div>
    </div>
  );
}
