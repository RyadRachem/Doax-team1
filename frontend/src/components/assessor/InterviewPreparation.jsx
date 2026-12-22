import { useEffect, useState } from 'react';
import { ClipboardList, FileText, RefreshCw, Sparkles } from 'lucide-react';
import { backend } from '../../services/agentApi.js';

function List({ items, empty = 'Non renseigné' }) {
  const values = (items || []).filter(Boolean);
  return values.length ? <ul className="rc-prep__list">{values.map((v) => <li key={v}>{v}</li>)}</ul>
    : <p className="rc-muted">{empty}</p>;
}

function Kit({ kits }) {
  const { kit, error, loading, retry } = kits;
  if (loading) return <p className="rc-muted">Chargement du kit d’entretien…</p>;
  if (error) {
    return (
      <div className="rc-alert rc-alert--warning rc-row-between">
        <span>Kit indisponible : {error}</span>
        <button type="button" className="rc-link" onClick={retry}><RefreshCw size={14} aria-hidden="true" /> Réessayer</button>
      </div>
    );
  }
  if (!kit) {
    return (
      <p className="rc-muted">
        Aucun kit préparé pour cet entretien. Il est créé quand l’évaluateur interne confirme le planning proposé par
        l’assistant.
      </p>
    );
  }
  const byCriterion = new Map();
  for (const q of kit.questions || []) byCriterion.set(q.criterion, [...(byCriterion.get(q.criterion) || []), q]);
  return (
    <div className="rc-stack-sm">
      <div className="rc-row">
        <span className="rc-pill">
          <Sparkles size={14} aria-hidden="true" />
          {kit.generated_by === 'ai' ? 'Questions préparées par l’IA' : 'Questions du modèle standard'}
        </span>
        <span className="rc-muted">Vos critères : {(kit.my_criteria || []).join(', ') || '—'}</span>
      </div>
      {kit.summary ? <p>{kit.summary}</p> : null}
      {kit.focus_points?.length ? (
        <div>
          <p className="rc-kpi__label">Points à vérifier</p>
          <List items={kit.focus_points} />
        </div>
      ) : null}
      {[...byCriterion].map(([criterion, questions]) => (
        <div key={criterion} className="rc-prep__criterion">
          <strong>{criterion}</strong>
          <ol className="rc-prep__questions">
            {questions.map((q) => (
              <li key={q.question}>
                {q.question}
                {q.look_for ? <div className="rc-muted">À observer : {q.look_for}</div> : null}
              </li>
            ))}
          </ol>
        </div>
      ))}
      <p className="rc-muted">
        L’IA prépare les questions, elle ne note jamais : les notes et les observations sont saisies par vous seul dans
        la fiche d’évaluation.
      </p>
    </div>
  );
}

/** Offer requirements and the CV profile from the backend (GET /assessor/interviews/{id}), plus the kit. */
export function InterviewPreparation({ interviewId, kits }) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState({ data: null, error: '', attempt: -1 });
  useEffect(() => {
    let alive = true;
    backend(`/assessor/interviews/${interviewId}`).then(
      (data) => alive && setState({ data, error: '', attempt }),
      (err) => alive && setState({ data: null, error: err?.message || 'Préparation indisponible.', attempt }),
    );
    return () => { alive = false; };
  }, [interviewId, attempt]);
  const loading = state.attempt !== attempt;
  const { data, error } = state;
  const offer = data?.offer;
  const cand = data?.candidate;
  const months = cand?.estimated_experience_months;

  return (
    <div className="rc-prep">
      <section>
        <h3 className="rc-prep__title"><ClipboardList size={16} aria-hidden="true" /> Kit d’entretien</h3>
        <Kit kits={kits} />
      </section>
      <section>
        <h3 className="rc-prep__title"><FileText size={16} aria-hidden="true" /> Offre et profil du candidat</h3>
        {loading ? <p className="rc-muted">Chargement…</p> : null}
        {!loading && error ? (
          <div className="rc-alert rc-alert--warning rc-row-between">
            <span>{error}</span>
            <button type="button" className="rc-link" onClick={() => setAttempt((n) => n + 1)}>
              <RefreshCw size={14} aria-hidden="true" /> Réessayer
            </button>
          </div>
        ) : null}
        {!loading && data ? (
          <div className="rc-prep__grid">
            <div>
              <p className="rc-kpi__label">Compétences demandées</p>
              <List items={(offer?.required_skills || []).map((s) => [s.name, s.level].filter(Boolean).join(' · '))} />
              {offer?.responsibilities ? (<><p className="rc-kpi__label">Missions</p><p>{offer.responsibilities}</p></>) : null}
              {offer?.qualifications ? (<><p className="rc-kpi__label">Profil recherché</p><p>{offer.qualifications}</p></>) : null}
            </div>
            <div>
              {cand ? (
                <>
                  <p className="rc-kpi__label">Profil extrait du CV</p>
                  <p className="rc-muted">
                    {months != null ? `Expérience estimée : ${Math.floor(months / 12)} an(s) ${months % 12} mois` : 'Expérience non estimée'}
                  </p>
                  <p className="rc-kpi__label">Compétences et technologies</p>
                  <List items={[...new Set([...(cand.skills || []), ...(cand.technologies || [])])]} />
                  <p className="rc-kpi__label">Expériences</p>
                  <List items={cand.experiences} />
                  <p className="rc-kpi__label">Formation</p>
                  <List items={cand.education} />
                  {cand.languages?.length ? (<><p className="rc-kpi__label">Langues</p><List items={cand.languages} /></>) : null}
                </>
              ) : (
                <p className="rc-muted">
                  {data.cv_available ? 'Le profil du CV n’a pas encore été extrait.' : 'L’accès au CV est fermé pour cet entretien.'}
                </p>
              )}
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}
