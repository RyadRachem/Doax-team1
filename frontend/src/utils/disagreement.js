/* Stage 9 disagreement analysis from submitted evaluation sheets and the deciders' own statements.
   Pure and deterministic: no model, no vote count, no ranking of candidates. */

export const DIVERGENCE_POINTS = 2;

export function analyseDisagreement({ candidates = [], evaluations = [], decision = null }) {
  const out = candidates.map((c) => {
    const sheets = evaluations.filter((e) => e.candidateId === c.id && e.status === 'submitted');
    const bySkill = new Map();
    for (const sheet of sheets) {
      for (const cr of sheet.criteria || []) {
        if (cr.score == null || !cr.name) continue;
        const row = bySkill.get(cr.name) || [];
        row.push({ evaluator: sheet.evaluatorName || 'Évaluateur', score: Number(cr.score), observation: cr.observation || '' });
        bySkill.set(cr.name, row);
      }
    }
    const skills = [...bySkill.entries()].map(([name, scores]) => {
      const values = scores.map((s) => s.score);
      const spread = values.length > 1 ? Math.max(...values) - Math.min(...values) : 0;
      return { name, scores, spread, divergent: values.length > 1 && spread >= DIVERGENCE_POINTS };
    }).sort((a, b) => b.spread - a.spread || a.name.localeCompare(b.name));
    const recommendations = sheets.filter((s) => s.recommendation)
      .map((s) => ({ evaluator: s.evaluatorName || 'Évaluateur', text: s.recommendation }));
    return { id: c.id, skills, recommendations };
  }).filter((c) => c.skills.length || c.recommendations.length);

  const positions = [];
  if (decision) {
    // Proposing counts as the proposer's own approval: the side whose validator is the proposer proposed.
    const proposer = decision.proposed_by && decision.proposed_by === decision.hr_validated_by ? 'DRH'
      : decision.proposed_by && decision.proposed_by === decision.manager_validated_by ? 'Responsable' : null;
    if (decision.justification) {
      positions.push({ side: proposer || 'Proposition', text: decision.justification, source: 'motivation de la proposition' });
    }
    if (decision.status === 'refused' && decision.refusal_reason) {
      const refuser = proposer === 'DRH' ? 'Responsable' : proposer === 'Responsable' ? 'DRH' : 'Refus';
      positions.push({ side: refuser, text: decision.refusal_reason, source: 'motif du refus' });
    }
  }
  return { candidates: out, positions };
}
