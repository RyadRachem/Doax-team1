import { useState } from 'react';
import { Clock, AlertTriangle, Plus } from 'lucide-react';
import { Card } from '../../components/Card.jsx';
import { Button } from '../../components/Button.jsx';
import { StatusBadge } from '../../components/StatusBadge.jsx';
import { FormField } from '../../components/FormField.jsx';
import { useToast } from '../../components/useToast.js';
import { useAuth } from '../../auth/useAuth.js';
import { declareAvailability, useRecruitmentStore } from '../../services/recruitmentService.js';
import { guardSubmit } from '../../components/guardSubmit.js';

export default function OperationnelAvailabilityPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const { availabilities } = useRecruitmentStore();

  const [date, setDate] = useState('2026-12-26');
  const [start, setStart] = useState('14:00');
  const [end, setEnd] = useState('16:00');
  const [type, setType] = useState('unavailable');
  const [reason, setReason] = useState('');

  const myAvailabilities = availabilities.filter(
    (a) => !user?.name || a.evaluatorName === user.name,
  );

  async function handleSubmit(e) {
    e.preventDefault();
    if (type !== 'available' && !reason.trim()) {
      showToast({
        message: 'Veuillez indiquer un motif obligatoire pour une indisponibilité ou un désistement.',
        tone: 'error',
      });
      return;
    }

    try {
      const result = await declareAvailability({
        date,
        start,
        end,
        type,
        reason: reason.trim(),
        actor: user,
      });
      setReason('');
      showToast({
        message:
          type === 'withdrawal'
            ? `Désistement enregistré${result.conflicts.length ? ` : ${result.conflicts.length} entretien(s) signalé(s) à reprogrammer` : ''}.`
            : 'Créneau ajouté à votre planning de disponibilité.',
        tone: type === 'withdrawal' ? 'info' : 'success',
      });
    } catch (err) {
      showToast({
        message: err?.message || 'Impossible d’enregistrer la déclaration.',
        tone: 'error',
      });
    }
  }

  return (
    <div className="rc-page">
      <div className="rc-page-header">
        <div>
          <h1>Mes disponibilités</h1>
          <p className="rc-page-header__subtitle">
            Déclarez vos indisponibilités ou un désistement motivé pour déclencher une reprogrammation.
          </p>
        </div>
      </div>

      <div className="rc-split-grid">
        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Déclarer un créneau</h2>
          <form className="rc-stack" onSubmit={guardSubmit(handleSubmit)}>
            <FormField
              id="avl-date"
              label="Date"
              type="date"
              required
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
            <div className="rc-row">
              <FormField
                id="avl-start"
                label="Heure de début"
                type="time"
                required
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
              <FormField
                id="avl-end"
                label="Heure de fin"
                type="time"
                required
                value={end}
                onChange={(e) => setEnd(e.target.value)}
              />
            </div>
            <FormField id="avl-type" label="Type de déclaration" required>
              <select
                id="avl-type"
                className="rc-field__input"
                value={type}
                onChange={(e) => setType(e.target.value)}
              >
                <option value="unavailable">Indisponibilité ponctuelle</option>
                <option value="available">Créneau ouvert aux entretiens</option>
                <option value="withdrawal">Désistement motivé (entretien existant)</option>
              </select>
            </FormField>
            <FormField
              id="avl-reason"
              label={type === 'withdrawal' ? 'Motif obligatoire du désistement' : 'Motif'}
              required={type !== 'available'}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Précisez la raison (imprévu médical, déplacement, réunion client...)"
            />
            {type === 'withdrawal' ? (
              <div className="rc-alert rc-alert--warning">
                <AlertTriangle size={18} aria-hidden="true" />
                <span>
                  Un désistement signale automatiquement tout entretien prévu sur ce créneau à l’évaluateur interne.
                </span>
              </div>
            ) : null}
            <Button type="submit" variant="primary" icon={Plus}>
              Enregistrer la déclaration
            </Button>
          </form>
        </Card>

        <Card>
          <h2 style={{ marginBottom: 'var(--space-4)' }}>Créneaux déclarés</h2>
          <div className="rc-stack">
            {myAvailabilities.map((item) => (
              <div
                key={item.id}
                style={{
                  padding: 'var(--space-3)',
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius)',
                }}
              >
                <div className="rc-row-between">
                  <span className="rc-row" style={{ gap: 'var(--space-2)' }}>
                    <Clock size={16} aria-hidden="true" />
                    <strong>
                      {item.date} · {item.start}–{item.end}
                    </strong>
                  </span>
                  <StatusBadge
                    status={
                      item.type === 'available'
                        ? 'accepted'
                        : item.type === 'withdrawal'
                          ? 'rejected'
                          : 'waiting'
                    }
                    label={
                      item.type === 'available'
                        ? 'Disponible'
                        : item.type === 'withdrawal'
                          ? 'Désistement'
                          : 'Indisponible'
                    }
                  />
                </div>
                {item.reason ? (
                  <p className="rc-muted" style={{ marginTop: 'var(--space-2)' }}>
                    {item.reason}
                  </p>
                ) : null}
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
