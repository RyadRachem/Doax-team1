"""Report the second operation independently after a schedule change has committed."""
import logging
from app.tools.backend_client import MockBackendClient

LOG = logging.getLogger(__name__)


def notify_after_change(backend, user, messages, key):
    # Never retry a scheduling operation to recover from an email failure.
    try:
        receipt = backend.send_candidate_messages(user, messages, idempotency_key=key)
    except Exception as exc:
        LOG.warning("Schedule notification unconfirmed (%s)", type(exc).__name__)
        receipt = {}
    expected = {m["candidate_id"] for m in messages}
    if isinstance(backend, MockBackendClient) and isinstance(receipt, dict):
        recipients = receipt.get("recipients")
        if (isinstance(recipients,list) and all(isinstance(r,str) for r in recipients)
                and len(set(recipients)) == len(recipients) == receipt.get("sent_count")
                and set(recipients) <= expected):
            count = len(recipients)
            if count == len(expected):
                return receipt, "demo_recorded", f"Démo · {count} notification(s) enregistrée(s), aucun email réel."
            return receipt, "partial" if count else "failed", (
                f"Démo · {count}/{len(expected)} notifications enregistrées. Vérifier les destinataires manquants.")
    return {}, "unknown", "Envoi non confirmé. Vérifier le journal des emails sans répéter la replanification."
