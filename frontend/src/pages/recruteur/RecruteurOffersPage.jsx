import { useState } from 'react';
import { Save, Send } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { EmptyState } from '../../components/EmptyState.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { SEARCH_CHANNELS } from '../../config/workflow.js';
import {
  savePostingDraft,
  submitOfferStrategy,
  submitPosting,
  useRecruitmentStore,
} from '../../services/recruitmentService.js';

function defaultPostingContent(rec) {
  return {
    title: rec.posting?.content?.title || rec.title || '',
    responsibilities: rec.posting?.content?.responsibilities || rec.justification || '',
    profile:
      rec.posting?.content?.profile ||
      (rec.skills || []).map((s) => s.name).join(', '),
    terms:
      rec.posting?.content?.terms ||
      `${rec.contractType || 'CDI'} · ${rec.location || 'Alger'}`,
  };
}

function defaultChannels(rec) {
  const existing = rec.strategy?.channels;
  if (Array.isArray(existing) && existing.length > 0) {
    return existing.map((ch) =>
      typeof ch === 'string'
        ? { name: ch, justification: '' }
        : { name: ch.name || '', justification: ch.justification || '' },
    );
  }
  return [
    { name: 'LinkedIn', justification: 'Ciblage direct des profils qualifiés.' },
    { name: 'Emploitic', justification: 'Large diffusion locale sur le marché algérien.' },
  ];
}

export default function RecruteurOffersPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { recruitments } = useRecruitmentStore();
  const [selectedId, setSelectedId] = useState(recruitments[0]?.id ?? '');
  const [postingDrafts, setPostingDrafts] = useState({});
  const [summaryDraft, setSummaryDraft] = useState({});
  const [channelsDraft, setChannelsDraft] = useState({});

  const rec = recruitments.find((r) => r.id === selectedId) ?? recruitments[0];
  if (!rec) {
    return (
      <div className="rc-page">
        <EmptyState
          title="Aucun recrutement disponible"
          description="Les dossiers validés par la DRH apparaîtront ici pour rédiger l'offre et la stratégie."
        />
      </div>
    );
  }

  const postingContent = postingDrafts[rec.id] ?? defaultPostingContent(rec);
  const summary = summaryDraft[rec.id] ?? rec.strategy?.summary ?? rec.justification ?? '';
  const channels = channelsDraft[rec.id] ?? defaultChannels(rec);

  function updatePostingField(field, value) {
    setPostingDrafts((prev) => ({
      ...prev,
      [rec.id]: { ...postingContent, [field]: value },
    }));
  }

  function toggleChannel(name) {
    const exists = channels.some((c) => c.name === name);
    const next = exists
      ? channels.filter((c) => c.name !== name)
      : [...channels, { name, justification: '' }];
    setChannelsDraft((prev) => ({ ...prev, [rec.id]: next }));
  }

  function updateChannelJustification(name, justification) {
    const next = channels.map((c) => (c.name === name ? { ...c, justification } : c));
    setChannelsDraft((prev) => ({ ...prev, [rec.id]: next }));
  }

  function handleSavePostingDraft() {
    try {
      savePostingDraft({
        id: rec.id,
        content: postingContent,
        actor: user || 'Inès Mansouri',
      });
      showToast({ message: `Brouillon d'offre enregistré pour ${rec.id}.`, tone: 'info' });
    } catch (err) {
      showToast({ message: err?.message || 'Impossible d’enregistrer le brouillon.', tone: 'error' });
    }
  }

  function handleSubmitPosting(e) {
    e.preventDefault();
    try {
      submitPosting({
        id: rec.id,
        content: postingContent,
        actor: user || 'Inès Mansouri',
      });
      showToast({
        message: `Offre ${rec.id} soumise à la DRH pour validation (étape 3).`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Soumission de l’offre impossible.', tone: 'error' });
    }
  }

  function handleSubmitStrategy(e) {
    e.preventDefault();
    if (channels.length === 0) {
      showToast({ message: 'Sélectionnez au moins un canal de recherche.', tone: 'error' });
      return;
    }
    const missingJustif = channels.find((c) => !String(c.justification || '').trim());
    if (missingJustif) {
      showToast({
        message: `La justification est obligatoire pour le canal « ${missingJustif.name} ».`,
        tone: 'error',
      });
      return;
    }

    try {
      submitOfferStrategy({
        id: rec.id,
        summary: summary.trim(),
        channels,
        actor: user || 'Inès Mansouri',
      });
      showToast({
        message: `Stratégie de recherche soumise à la DRH pour ${rec.title}.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible de soumettre la stratégie.',
        tone: 'error',
      });
    }
  }

  const postingStatus = rec.posting?.status || 'none';
  const strategyStatus = rec.strategy?.status || 'none';

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Offres et stratégies de sourcing</h1>
          <p className="rc-page-header__subtitle">
            Rédaction des annonces versionnées (étape 3) et sélection des canaux justifiés soumis à validation DRH (étape 4).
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

      <div className="rc-stack">
        <Card>
          <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
            <div>
              <div className="rc-row">
                <h2>Offre d&apos;emploi — {rec.title}</h2>
                <StatusBadge
                  status={postingStatus === 'approved' ? 'accepted' : postingStatus === 'none' ? 'waiting' : postingStatus}
                  label={
                    postingStatus === 'approved'
                      ? `Offre ${rec.posting?.version || ''} · Validée`
                      : postingStatus === 'returned'
                        ? `Offre ${rec.posting?.version || ''} · À corriger`
                        : postingStatus === 'waiting'
                          ? `Offre ${rec.posting?.version || ''} · En attente DRH`
                          : 'Brouillon initial'
                  }
                />
              </div>
              <p className="rc-muted">
                {rec.id} · {rec.location} · Étape {rec.currentStep}/9
              </p>
            </div>
          </div>

          {rec.posting?.drhComment ? (
            <div className="rc-alert rc-alert--info" style={{ marginBottom: 'var(--space-4)' }}>
              <span>
                <strong>Commentaire DRH (offre) :</strong> {rec.posting.drhComment}
              </span>
            </div>
          ) : null}

          <form className="rc-stack" onSubmit={handleSubmitPosting}>
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Intitulé de l&apos;offre *</span>
              <input
                type="text"
                className="rc-input-inline"
                value={postingContent.title}
                onChange={(e) => updatePostingField('title', e.target.value)}
              />
            </label>
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Missions et responsabilités *</span>
              <textarea
                className="rc-textarea"
                value={postingContent.responsibilities}
                onChange={(e) => updatePostingField('responsibilities', e.target.value)}
              />
            </label>
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Profil recherché *</span>
              <textarea
                className="rc-textarea"
                value={postingContent.profile}
                onChange={(e) => updatePostingField('profile', e.target.value)}
              />
            </label>
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Conditions (contrat, lieu, rémunération) *</span>
              <input
                type="text"
                className="rc-input-inline"
                value={postingContent.terms}
                onChange={(e) => updatePostingField('terms', e.target.value)}
              />
            </label>
            <div className="rc-row">
              <Button type="button" variant="secondary" icon={Save} onClick={handleSavePostingDraft}>
                Enregistrer brouillon
              </Button>
              <Button type="submit" variant="primary" icon={Send}>
                Soumettre l&apos;offre à la DRH
              </Button>
            </div>
          </form>
        </Card>

        <Card>
          <div className="rc-row-between" style={{ marginBottom: 'var(--space-4)' }}>
            <div>
              <div className="rc-row">
                <h2>Stratégie de recherche &amp; canaux</h2>
                <StatusBadge
                  status={strategyStatus === 'accepted' ? 'accepted' : strategyStatus === 'none' ? 'waiting' : strategyStatus}
                  label={
                    strategyStatus === 'accepted'
                      ? `Stratégie ${rec.strategy?.version || ''} · Validée`
                      : strategyStatus === 'returned'
                        ? `Stratégie ${rec.strategy?.version || ''} · À corriger`
                        : strategyStatus === 'waiting'
                          ? `Stratégie ${rec.strategy?.version || ''} · En attente DRH`
                          : 'Non soumise'
                  }
                />
              </div>
              <p className="rc-muted">Chaque canal sélectionné requiert une justification explicite.</p>
            </div>
          </div>

          {rec.strategy?.drhComment ? (
            <div className="rc-alert rc-alert--info" style={{ marginBottom: 'var(--space-4)' }}>
              <span>
                <strong>Commentaire DRH (stratégie) :</strong> {rec.strategy.drhComment}
              </span>
            </div>
          ) : null}

          <form className="rc-stack" onSubmit={handleSubmitStrategy}>
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Note de stratégie globale</span>
              <textarea
                className="rc-textarea"
                value={summary}
                onChange={(e) => setSummaryDraft((prev) => ({ ...prev, [rec.id]: e.target.value }))}
              />
            </label>

            <div className="rc-stack-sm">
              <span className="rc-kpi__label">Canaux de diffusion</span>
              <div className="rc-row">
                {SEARCH_CHANNELS.map((ch) => {
                  const active = channels.some((c) => c.name === ch);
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

              {channels.map((ch) => (
                <label key={ch.name} className="rc-stack-sm" style={{ marginTop: 6 }}>
                  <span className="rc-muted" style={{ fontSize: 12 }}>
                    Justification pour <strong>{ch.name}</strong> *
                  </span>
                  <input
                    type="text"
                    className="rc-input-inline"
                    placeholder={`Pourquoi utiliser ${ch.name} pour ce poste ?`}
                    value={ch.justification}
                    onChange={(e) => updateChannelJustification(ch.name, e.target.value)}
                  />
                </label>
              ))}
            </div>

            <div>
              <Button type="submit" variant="primary" icon={Send}>
                Soumettre la stratégie à la DRH
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
}
