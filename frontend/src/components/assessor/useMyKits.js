import { useEffect, useState } from 'react';
import { agent } from '../../services/agentApi.js';

/**
 * Interview kits of the signed-in assessor, from the agent (GET /assessor/interview-kits). The agent keeps only
 * the assessor's own interviews and, inside each kit, only the questions for the criteria they evaluate.
 */
export function useMyKits(enabled) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState({ kits: null, error: '', attempt: -1 });
  useEffect(() => {
    if (!enabled) return undefined;
    let alive = true;
    agent('/assessor/interview-kits').then(
      (rows) => alive && setState({ kits: new Map((rows || []).map((k) => [k.interview_id, k])), error: '', attempt }),
      (err) => alive && setState({ kits: null, error: err?.message || 'Kits indisponibles.', attempt }),
    );
    return () => { alive = false; };
  }, [enabled, attempt]);
  return { ...state, loading: enabled && state.attempt !== attempt, retry: () => setAttempt((n) => n + 1) };
}
