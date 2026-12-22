import { useState } from 'react';
import { CheckCircle2, RotateCcw, ShieldCheck, UserX, XCircle } from 'lucide-react';
import { Button } from '../Button.jsx';
import { StatusBadge } from '../StatusBadge.jsx';
import { useToast } from '../useToast.js';
import { refs } from '../../services/live/data.js';
import { useRecruitmentStore } from '../../services/recruitmentService.js';
import { DisagreementAnalysis } from './DisagreementAnalysis.jsx';
import {
  approveDecision,
  proposeDecision,
  recordFinalDecision,
  refuseDecision,
  requestComplementaryFor,
} from '../../services/live/actions.js';

/**
 * Live final decision (stage 9), the same dossier for the DRH and the manager.
 * Every state comes from the backend decision: a side's approval is only its own explicit action
 * (proposing counts as the proposer's approval, and the button says so), and only the DRH records the
 * decision once both sides approved the same version (POST /close).
 */
export function LiveDecisionPanel({ rec, candidates, role }) {
  const { showToast } = useToast();
  const { evaluations } = useRecruitmentStore();
  const isHr = role === 'drh';
  const meta = refs.requests.get(rec.id) || {};
  const d = meta.decision || null;
  const open = d && (d.status === 'pending' || d.status === 'validated');
  const closed = meta.status === 'closed';
  const evaluated = candidates.filter((c) => refs.applications.get(c.id)?.status === 'evaluated');
  const nameOf = (id) => candidates.find((c) => c.id === id)?.name || 'Candidat';
  const myApproval = d && (isHr ? d.hr_validated_at : d.manager_validated_at);
  const otherApproval = d && (isHr ? d.manager_validated_at : d.hr_validated_at);
  const other = isHr ? 'le responsable' : 'la DRH';
  const ofOther = isHr ? 'du responsable' : 'de la DRH';
  const limit = Math.max(1, Number(rec.headcount) || 1);

  const [selected, setSelected] = useState([]);
  const [nobody, setNobody] = useState(false);
  const [justification, setJustification] = useState('');
  const [reason, setReason] = useState('');
  const [extraIds, setExtraIds] = useState([]);
  const [extraReason, setExtraReason] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  async function act(label, work, success) {
    setBusy(label);
    setError('');
    try {
      await work();
      showToast({ message: success, tone: 'success' });
      return true;
    } catch (e) {
      setError(e?.message || 'Action refusée par le serveur.');
      return false;
    } finally {
      setBusy('');
    }
  }

  function toggle(id) {
    setNobody(false);
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id)
      : prev.length < limit ? [...prev, id] : prev));
  }

  const selection = d ? (d.kind === 'hire_nobody' ? 'Aucun candidat retenu'
    : (d.application_ids || []).map(nameOf).join(', ')) : '';

  let status = { tone: 'neutral', label: 'Aucune proposition' };
  if (closed && d?.status === 'validated') status = { tone: 'success', label: 'Décision enregistrée par la DRH' };
  else if (d?.status === 'validated') status = { tone: 'accepted', label: 'Approuvée par les deux parties · à enregistrer' };
  else if (d?.status === 'pending') status = { tone: 'waiting', label: myApproval ? `En attente ${ofOther}` : 'Votre approbation est attendue' };
  else if (d?.status === 'refused') status = { tone: 'returned', label: 'Proposition refusée' };
  else if (d?.status === 'superseded') status = { tone: 'info', label: 'Évaluation complémentaire en cours' };

  return (
    <section className="rc-stack-sm" aria-label="Décision finale" style={{ paddingTop: 'var(--space-4)', borderTop: '1px solid var(--border)' }}>
      <div className="rc-row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <strong>Décision finale</strong>
        <StatusBadge status={status.tone} label={status.label} />
        {d?.created_at ? <span className="rc-muted">Proposée le {new Date(d.created_at).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Africa/Algiers' })}</span> : null}
      </div>

      {d ? (
        <div className="rc-stack-sm" style={{ fontSize: 14 }}>
          <span><strong>Proposition :</strong> {selection}</span>
          {d.justification ? <span><strong>Motivation :</strong> {d.justification}</span> : null}
          <span>
            <strong>DRH :</strong> {d.hr_validated_at ? 'approuvée' : d.status === 'refused' && !d.hr_validated_at ? 'refusée' : 'en attente'}
            {' · '}
            <strong>Responsable :</strong> {d.manager_validated_at ? 'approuvée' : d.status === 'refused' && d.hr_validated_at ? 'refusée' : 'en attente'}
          </span>
          {d.status === 'refused' && d.refusal_reason ? <span><strong>Motif du refus :</strong> {d.refusal_reason}</span> : null}
        </div>
      ) : null}

      <DisagreementAnalysis candidates={evaluated} evaluations={(evaluations || []).filter((e) => e.recruitmentId === rec.id)}
        decision={d} nameOf={nameOf} />

      {error ? <p role="alert" className="rc-alert rc-alert--warning" style={{ margin: 0 }}>{error}</p> : null}

      {closed ? null : (
        <>
          {/* 1. No open decision: propose (counts as my approval, stated on the button). */}
          {!open ? (
            meta.stage < 9 ? (
              <p className="rc-muted" style={{ margin: 0 }}>La décision s’ouvre à l’étape 9, après la transmission de la synthèse.</p>
            ) : (
              <div className="rc-stack-sm">
                <span className="rc-muted">Sélectionnez jusqu’à {limit} candidat(s) évalué(s), ou « Aucun candidat retenu ».</span>
                <div className="rc-row" style={{ flexWrap: 'wrap', gap: 8 }}>
                  {evaluated.map((c) => (
                    <label key={c.id} className="rc-pill" style={{ cursor: 'pointer' }}>
                      <input type="checkbox" checked={selected.includes(c.id)} onChange={() => toggle(c.id)} /> {c.name}
                    </label>
                  ))}
                  <label className="rc-pill" style={{ cursor: 'pointer' }}>
                    <input type="checkbox" checked={nobody} onChange={(e) => { setNobody(e.target.checked); setSelected([]); }} /> Aucun candidat retenu
                  </label>
                </div>
                {evaluated.length === 0 ? <span className="rc-muted">Aucun candidat évalué pour ce recrutement.</span> : null}
                <textarea className="rc-textarea" aria-label="Motivation de la décision" placeholder="Motivation (obligatoire, 10 caractères minimum)…"
                  value={justification} onChange={(e) => setJustification(e.target.value)} />
                <div>
                  <Button variant="primary" size="sm" icon={nobody ? UserX : CheckCircle2}
                    disabled={Boolean(busy) || (!nobody && !selected.length) || justification.trim().length < 10}
                    loading={busy === 'propose'}
                    onClick={() => act('propose', () => proposeDecision({ id: rec.id, applicationIds: selected, nobody, justification: justification.trim() }),
                      `Proposition envoyée : elle compte comme votre approbation, ${other} doit maintenant l’approuver.`)
                      .then((ok) => { if (ok) { setSelected([]); setNobody(false); setJustification(''); } })}>
                    Proposer et approuver cette décision
                  </Button>
                </div>
              </div>
            )
          ) : null}

          {/* 2. Pending and waiting on me: approve or refuse with a reason. */}
          {d?.status === 'pending' && !myApproval ? (
            <div className="rc-stack-sm">
              <div className="rc-row" style={{ flexWrap: 'wrap', gap: 8 }}>
                <Button variant="primary" size="sm" icon={CheckCircle2} disabled={Boolean(busy)} loading={busy === 'approve'}
                  onClick={() => act('approve', () => approveDecision({ id: rec.id }),
                    isHr ? 'Décision approuvée par les deux parties. Vous pouvez maintenant l’enregistrer officiellement.'
                      : 'Décision approuvée. La DRH doit maintenant l’enregistrer officiellement.')}>
                  Approuver cette décision
                </Button>
              </div>
              <div className="rc-row" style={{ gap: 8 }}>
                <input className="rc-input-inline" style={{ flex: 1 }} aria-label="Motif du désaccord"
                  placeholder="Motif du désaccord (obligatoire pour refuser)…" value={reason} onChange={(e) => setReason(e.target.value)} />
                <Button variant="danger" size="sm" icon={XCircle} disabled={Boolean(busy) || reason.trim().length < 10}
                  loading={busy === 'refuse'}
                  onClick={() => act('refuse', () => refuseDecision({ id: rec.id, reason: reason.trim() }),
                    'Désaccord enregistré : une nouvelle proposition ou une évaluation complémentaire est nécessaire.')
                    .then((ok) => { if (ok) setReason(''); })}>
                  Refuser
                </Button>
              </div>
            </div>
          ) : null}

          {d?.status === 'pending' && myApproval && !otherApproval ? (
            <p className="rc-muted" style={{ margin: 0 }}>Vous avez approuvé cette proposition. En attente {ofOther}.</p>
          ) : null}

          {/* 3. Both approved: only the DRH records it, exactly once. */}
          {d?.status === 'validated' ? (isHr ? (
            <div className="rc-stack-sm">
              <textarea className="rc-textarea" aria-label="Note officielle" placeholder="Note officielle (facultative)…"
                value={justification} onChange={(e) => setJustification(e.target.value)} />
              <div>
                <Button variant="primary" size="sm" icon={ShieldCheck} disabled={Boolean(busy)} loading={busy === 'record'}
                  onClick={() => act('record', () => recordFinalDecision({ id: rec.id, note: justification }),
                    'Décision finale enregistrée officiellement. Le recrutement est clôturé.')}>
                  Enregistrer officiellement et clôturer
                </Button>
              </div>
            </div>
          ) : (
            <p className="rc-muted" style={{ margin: 0 }}>Les deux parties ont approuvé. La DRH doit maintenant enregistrer officiellement la décision.</p>
          )) : null}

          {/* Additional evaluation: possible until the decision is approved by both sides. */}
          {meta.stage >= 9 && d?.status !== 'validated' && evaluated.length > 0 ? (
            <details>
              <summary style={{ cursor: 'pointer' }}>Demander une évaluation complémentaire</summary>
              <div className="rc-stack-sm" style={{ marginTop: 8 }}>
                <div className="rc-row" style={{ flexWrap: 'wrap', gap: 8 }}>
                  {evaluated.map((c) => (
                    <label key={c.id} className="rc-pill" style={{ cursor: 'pointer' }}>
                      <input type="checkbox" checked={extraIds.includes(c.id)}
                        onChange={() => setExtraIds((p) => (p.includes(c.id) ? p.filter((x) => x !== c.id) : [...p, c.id]))} /> {c.name}
                    </label>
                  ))}
                </div>
                <div className="rc-row" style={{ gap: 8 }}>
                  <input className="rc-input-inline" style={{ flex: 1 }} aria-label="Motif de l’évaluation complémentaire"
                    placeholder="Candidats et critères à revoir (obligatoire)…" value={extraReason} onChange={(e) => setExtraReason(e.target.value)} />
                  <Button variant="secondary" size="sm" icon={RotateCcw}
                    disabled={Boolean(busy) || !extraIds.length || extraReason.trim().length < 10} loading={busy === 'extra'}
                    onClick={() => act('extra', () => requestComplementaryFor({ id: rec.id, applicationIds: extraIds, reason: extraReason.trim() }),
                      'Évaluation complémentaire demandée. Une proposition en attente est remplacée ; l’historique est conservé.')
                      .then((ok) => { if (ok) { setExtraIds([]); setExtraReason(''); } })}>
                    Demander
                  </Button>
                </div>
              </div>
            </details>
          ) : null}
        </>
      )}
    </section>
  );
}
