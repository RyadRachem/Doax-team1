import { useState } from 'react';
import { Mail, Send } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { sendCandidateEmails, useRecruitmentStore } from '../../services/recruitmentService.js';

const TEMPLATES = [
  {
    id: 'invite',
    label: 'Invitation entretien',
    subject: 'Doxa — Invitation à votre entretien',
    body: 'Bonjour, nous avons le plaisir de vous convier à un entretien avec notre équipe métier.',
  },
  {
    id: 'reject',
    label: 'Réponse négative après présélection',
    subject: 'Suite à votre candidature chez Doxa',
    body: 'Bonjour, nous vous remercions pour l’intérêt porté à Doxa. Votre profil n’a pas été retenu pour cette étape.',
  },
];

export default function RecruteurFollowupPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { emailLogs, candidates } = useRecruitmentStore();
  const [templateId, setTemplateId] = useState('invite');
  const [selectedNames, setSelectedNames] = useState(['Lina Cherifi']);

  const template = TEMPLATES.find((t) => t.id === templateId) ?? TEMPLATES[0];
  const uniqueRecipients = Array.from(
    new Map(candidates.map((c) => [c.name, c])).values(),
  ).slice(0, 6);

  function toggleRecipient(name) {
    setSelectedNames((prev) =>
      prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name],
    );
  }

  async function handleSendBatch() {
    if (selectedNames.length === 0) {
      showToast({ message: 'Sélectionnez au moins un destinataire.', tone: 'error' });
      return;
    }
    try {
      await sendCandidateEmails({
        candidateNames: selectedNames,
        recruitmentTitle: 'Campagne de suivi Doxa',
        template: template.label,
        subject: template.subject,
        actor: user?.name || 'Inès Mansouri',
      });
      showToast({
        message: `${selectedNames.length} e-mail(s) envoyé(s) et tracés dans l'historique.`,
        tone: 'success',
      });
    } catch (err) {
      showToast({ message: err?.message || 'Action refusée par le serveur.', tone: 'error' });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Suivi candidats &amp; e-mails</h1>
          <p className="rc-page-header__subtitle">
            Modèles d&apos;e-mails, prévisualisation avant envoi groupé et journal des notifications.
          </p>
        </div>
      </div>

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Préparer un envoi groupé</h2>
          <div className="rc-stack">
            <label className="rc-stack-sm">
              <span className="rc-kpi__label">Modèle d&apos;e-mail</span>
              <select
                className="rc-select-inline"
                value={templateId}
                onChange={(e) => setTemplateId(e.target.value)}
              >
                {TEMPLATES.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>

            <div className="rc-stack-sm">
              <span className="rc-kpi__label">Destinataires</span>
              <div className="rc-row">
                {uniqueRecipients.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`rc-tab ${selectedNames.includes(c.name) ? 'rc-tab--active' : ''}`}
                    onClick={() => toggleRecipient(c.name)}
                  >
                    {c.name}
                  </button>
                ))}
              </div>
            </div>

            <div
              style={{
                padding: 'var(--space-3)',
                background: 'var(--bg)',
                borderRadius: 'var(--radius)',
                border: '1px solid var(--border)',
              }}
            >
              <div className="rc-kpi__label">Prévisualisation</div>
              <div style={{ fontWeight: 600, marginTop: 4 }}>{template.subject}</div>
              <p className="rc-muted" style={{ marginTop: 6 }}>
                {template.body}
              </p>
            </div>

            <Button variant="primary" icon={Send} onClick={handleSendBatch}>
              Envoyer à {selectedNames.length} candidat(s)
            </Button>
          </div>
        </Card>

        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Historique des e-mails</h2>
          <div className="rc-stack-sm">
            {emailLogs.map((log) => (
              <div
                key={log.id}
                style={{
                  padding: 'var(--space-3)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                }}
              >
                <div className="rc-row-between">
                  <span className="rc-row" style={{ gap: 6 }}>
                    <Mail size={15} aria-hidden="true" />
                    <strong>{log.candidateName}</strong>
                  </span>
                  <StatusBadge status={log.status} label="Envoyé" />
                </div>
                <div className="rc-muted" style={{ marginTop: 4 }}>
                  {log.template} · {log.sentAt}
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
