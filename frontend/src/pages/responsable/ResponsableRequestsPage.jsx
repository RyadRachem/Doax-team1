import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Plus,
  RotateCcw,
  Undo2,
  Sparkles,
  CheckCircle2,
  Trash2,
  AlertCircle,
  Briefcase,
  SlidersHorizontal,
  FileText,
  Award,
  ShieldCheck,
} from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { FormField } from '../../components/FormField.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { Reveal, Spinner } from '../../components/Motion.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { useI18n } from '../../i18n/index.jsx';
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
import './ResponsableRequestsPage.css';

const FORM_SECTIONS = [
  { id: 'sec-assistant', key: 'requests.secAssistant', icon: Sparkles },
  { id: 'sec-general', key: 'requests.secGeneral', icon: Briefcase },
  { id: 'sec-conditions', key: 'requests.secConditions', icon: SlidersHorizontal },
  { id: 'sec-justification', key: 'requests.secJustification', icon: FileText },
  { id: 'sec-skills', key: 'requests.secSkills', icon: Award },
];

export default function ResponsableRequestsPage() {
  const { user } = useAuth();
  const { t, tr } = useI18n();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();

  const [showCreate, setShowCreate] = useState(false);
  const [activeSection, setActiveSection] = useState('sec-assistant');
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

  function handleJumpToSection(sectionId) {
    setActiveSection(sectionId);
    const el = document.getElementById(sectionId);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  async function handleRunAssistant(e) {
    if (e) e.preventDefault();
    if (!aiPrompt.trim()) {
      setAiError('Décrivez brièvement votre besoin pour lancer l’assistant.');
      return;
    }
    setAiError('');
    setAiLoading(true);
    const res = await invokeAiWithResilience(
      async () => {
        await new Promise((resolve) => window.setTimeout(resolve, 900));
        return analyzeJobRequestDraft({ rawPrompt: aiPrompt, answers: aiAnswers });
      },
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
      {showCreate ? (
        <Reveal className="rc-req-shell">
          <aside className="rc-req-rail" aria-label={t('requests.sectionsLabel')}>
            <div className="rc-req-rail__label">{t('requests.sectionsLabel')}</div>
            {FORM_SECTIONS.map((sec) => {
              const Icon = sec.icon;
              const isActive = activeSection === sec.id;
              return (
                <button
                  key={sec.id}
                  type="button"
                  className={`rc-req-rail__item ${isActive ? 'rc-req-rail__item--active' : ''}`.trim()}
                  onClick={() => handleJumpToSection(sec.id)}
                >
                  <span className="rc-req-rail__item-main">
                    <Icon size={16} aria-hidden="true" />
                    <span>{t(sec.key)}</span>
                  </span>
                  {sec.id === 'sec-skills' ? (
                    <span className="rc-req-rail__count">{skills.length}</span>
                  ) : null}
                </button>
              );
            })}
            <div className="rc-req-rail__footer">
              {t('common.requiredNotice')}
            </div>
          </aside>

          <form className="rc-req-panel" onSubmit={handleCreate}>
            <div className="rc-req-panel__head">
              <div>
                <h2 className="rc-req-panel__title">{t('requests.formTitle')}</h2>
                <p className="rc-req-panel__subtitle">
                  {t('requests.formSubtitle')}
                </p>
              </div>
              {aiGeneratedFlag ? (
                <span className="rc-req-ai-box__badge">
                  <Sparkles size={13} aria-hidden="true" />
                  <span>{t('requests.aiBadgePrefilled')}</span>
                </span>
              ) : null}
            </div>

            <section id="sec-assistant" className="rc-req-section">
              <div className="rc-req-ai-box">
                <div className="rc-req-ai-box__head">
                  <div className="rc-req-ai-box__title">
                    <span className="rc-req-ai-box__icon" aria-hidden="true">
                      <Sparkles size={15} />
                    </span>
                    <span>{t('requests.aiTitle')}</span>
                  </div>
                  <span className="rc-req-ai-box__badge">
                    <ShieldCheck size={13} aria-hidden="true" />
                    <span>{t('requests.aiValidationBadge')}</span>
                  </span>
                </div>

                <div className="rc-req-ai-box__row">
                  <input
                    type="text"
                    className="rc-req-ai-box__input"
                    placeholder={t('requests.aiPlaceholder')}
                    aria-label={t('requests.aiPlaceholder')}
                    value={aiPrompt}
                    onChange={(e) => setAiPrompt(e.target.value)}
                  />
                  <Button variant="primary" loading={aiLoading} onClick={handleRunAssistant}>
                    {t('requests.aiAnalyzeBtn')}
                  </Button>
                </div>

                <p className="rc-req-ai-box__hint">
                  {t('requests.aiHint')}
                </p>

                {aiLoading ? (
                  <div className="rc-row" style={{ gap: 8 }}>
                    <Spinner size="sm" label={t('requests.aiAnalyzing')} />
                    <span className="rc-muted">{t('requests.aiAnalyzing')}</span>
                  </div>
                ) : null}

                {aiError ? (
                  <div className="rc-alert rc-alert--warning">
                    <AlertCircle size={16} aria-hidden="true" />
                    <span>{aiError}</span>
                  </div>
                ) : null}

                {aiQuestions.length > 0 ? (
                  <div className="rc-req-ai-questions">
                    <strong style={{ fontSize: 13 }}>Questions de clarification :</strong>
                    <div className="rc-req-grid-2">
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
                    </div>
                    <div>
                      <Button variant="secondary" size="sm" loading={aiLoading} onClick={handleRunAssistant}>
                        Affiner le brouillon avec mes réponses
                      </Button>
                    </div>
                  </div>
                ) : null}

                {aiGeneratedFlag ? (
                  <div className="rc-alert rc-alert--info">
                    <span>
                      Brouillon pré-rempli par l’assistant IA. Tous les champs et niveaux de compétences restent modifiables avant soumission.
                    </span>
                  </div>
                ) : null}
              </div>
            </section>

            <section id="sec-general" className="rc-req-section">
              <div className="rc-req-section__head">
                <div>
                  <h3 className="rc-req-section__title">Informations générales</h3>
                  <p className="rc-req-section__desc">
                    Identification du poste, entité de rattachement et lieu d’exercice.
                  </p>
                </div>
              </div>

              <div className="rc-req-grid-2">
                <div className="rc-req-span-2">
                  <FormField
                    id="req-title"
                    label="Intitulé du poste"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="ex: Responsable grands comptes B2B"
                  />
                </div>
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
              </div>
            </section>

            <section id="sec-conditions" className="rc-req-section">
              <div className="rc-req-section__head">
                <div>
                  <h3 className="rc-req-section__title">Conditions de recrutement</h3>
                  <p className="rc-req-section__desc">
                    Format contractuel, priorité et nombre de postes à ouvrir.
                  </p>
                </div>
              </div>

              <div className="rc-req-grid-3">
                <FormField id="req-contract" label="Type de contrat" required>
                  <select
                    id="req-contract"
                    className="rc-field__input"
                    value={contractType}
                    onChange={(e) => setContractType(e.target.value)}
                  >
                    <option value="CDI">CDI</option>
                    <option value="CDD 12 mois">CDD 12 mois</option>
                    <option value="Stage pré-embauche">Stage pré-embauche</option>
                  </select>
                </FormField>

                <FormField id="req-urgency" label="Urgence">
                  <select
                    id="req-urgency"
                    className="rc-field__input"
                    value={urgency}
                    onChange={(e) => setUrgency(e.target.value)}
                  >
                    <option value="Haute">Urgence haute</option>
                    <option value="Normale">Urgence normale</option>
                    <option value="Basse">Urgence basse</option>
                  </select>
                </FormField>

                <FormField id="req-headcount" label="Nombre de postes">
                  <input
                    id="req-headcount"
                    type="number"
                    min={1}
                    max={10}
                    className="rc-field__input"
                    value={headcount}
                    onChange={(e) => setHeadcount(e.target.value)}
                  />
                </FormField>
              </div>
            </section>

            <section id="sec-justification" className="rc-req-section">
              <div className="rc-req-section__head">
                <div>
                  <h3 className="rc-req-section__title">Justification métier</h3>
                  <p className="rc-req-section__desc">
                    Contexte opérationnel, indicateurs chiffrés et description des missions.
                  </p>
                </div>
              </div>

              <div className="rc-req-grid-2">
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
                <span className="rc-req-label">
                  Description du poste &amp; justification
                  <span className="rc-req-required" aria-hidden="true">*</span>
                </span>
                <textarea
                  className="rc-req-textarea"
                  value={justification}
                  onChange={(e) => setJustification(e.target.value)}
                  placeholder="Missions, responsabilités, expérience attendue, impact..."
                />
              </label>
            </section>

            <section id="sec-skills" className="rc-req-section">
              <div className="rc-req-section__head">
                <div>
                  <h3 className="rc-req-section__title">Compétences qualifiées</h3>
                  <p className="rc-req-section__desc">
                    Classez chaque compétence selon son importance pour le poste ({skills.length} définie{skills.length > 1 ? 's' : ''}).
                  </p>
                </div>
              </div>

              <div className="rc-req-skill-bar">
                <input
                  type="text"
                  className="rc-input-inline rc-req-skill-bar__input"
                  placeholder="Nom de la compétence"
                  aria-label="Nom de la compétence"
                  value={skillName}
                  onChange={(e) => setSkillName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddSkill();
                    }
                  }}
                />
                <select
                  className="rc-select-inline"
                  aria-label="Niveau de la compétence"
                  value={skillTier}
                  onChange={(e) => setSkillTier(e.target.value)}
                >
                  <option value="must_have">{SKILL_TIERS.MUST_HAVE}</option>
                  <option value="nice_to_have">{SKILL_TIERS.NICE_TO_HAVE}</option>
                  <option value="learnable">{SKILL_TIERS.LEARNABLE}</option>
                </select>
                <Button type="button" variant="secondary" icon={Plus} onClick={handleAddSkill}>
                  Ajouter
                </Button>
              </div>

              <div className="rc-req-skill-list">
                {skills.map((s, idx) => (
                  <div key={`${s.name}-${idx}`} className="rc-req-skill-card">
                    <div className="rc-req-skill-card__main">
                      <div className="rc-req-skill-card__title">
                        <span
                          className={`rc-req-tier-dot rc-req-tier-dot--${s.tier || 'nice_to_have'}`}
                          aria-hidden="true"
                        />
                        <span>{s.name}</span>
                      </div>
                      {s.reason ? (
                        <div className="rc-req-skill-card__reason">
                          Justification : {s.reason}
                        </div>
                      ) : null}
                    </div>
                    <div className="rc-req-skill-card__actions">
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
                        type="button"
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
            </section>

            <div className="rc-req-footer">
              <label className="rc-req-confirm">
                <input
                  type="checkbox"
                  checked={confirmedBeforeSubmit}
                  onChange={(e) => setConfirmedBeforeSubmit(e.target.checked)}
                />
                <span>
                  Je confirme avoir relu l’intitulé, la fiche de poste et le classement des compétences avant transmission à la DRH.
                </span>
              </label>

              <div className="rc-req-footer__actions">
                <Button type="button" variant="secondary" onClick={() => setShowCreate(false)}>
                  {t('common.cancel')}
                </Button>
                <Button type="submit" variant="primary" icon={CheckCircle2}>
                  {t('requests.submitBtn')}
                </Button>
              </div>
            </div>
          </form>
        </Reveal>
      ) : null}

      <div className="rc-stack">
        <div className="rc-row-between">
          <h2 className="rc-req-list-title">{t('requests.recordedListTitle', { count: recruitments.length })}</h2>
          <div className="rc-page-header__actions">
            {showCreate ? (
              <Button variant="secondary" onClick={() => setShowCreate(false)}>
                {t('common.closeForm')}
              </Button>
            ) : null}
            <Button
              variant="primary"
              icon={Plus}
              onClick={() => {
                if (showCreate) {
                  handleJumpToSection('sec-assistant');
                } else {
                  setShowCreate(true);
                }
              }}
            >
              {t('common.createRequest')}
            </Button>
          </div>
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
                  {rec.id} · {rec.department} · {rec.location} · {tr(rec.contractType)} ({t('requests.postCount', { count: rec.headcount, plural: rec.headcount > 1 ? 's' : '' })})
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
