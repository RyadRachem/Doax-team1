"""Candidate messaging action (Phase G): FR/EN templates, bulk preview, UI confirm before send."""

from app.actions.base import ActionSpec, PrepareResult
from app.actions.candidate_magic_link import links
from app.core.permissions import Role, UserContext
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.tools.backend_client import BackendClient

SUPPORTED_KINDS = {
    "shortlisted",
    "rejected",
    "selected",
    "not_selected",
    "interview_invitation",
    "schedule_change",
    "missing_documents",
}

_TEMPLATES = {
    "fr": {
        "shortlisted": (
            "Mise à jour de votre candidature — {role_title}",
            "Bonjour {name},\n\nBonne nouvelle : votre candidature pour le poste {role_title} a été présélectionnée. "
            "Notre équipe reviendra vers vous très prochainement pour les prochaines étapes.\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
        "rejected": (
            "Suite de votre candidature — {role_title}",
            "Bonjour {name},\n\nNous vous remercions pour l'intérêt porté au poste {role_title}. "
            "Après examen attentif de votre dossier, nous ne pouvons malheureusement pas retenir votre candidature pour cette étape.\n\n"
            "Nous vous souhaitons plein succès dans la suite de votre parcours.\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
        "selected": (
            "Décision concernant votre candidature — {role_title}",
            "Bonjour {name},\n\nNous avons le plaisir de vous informer que votre candidature pour le poste {role_title} a été retenue. "
            "Les ressources humaines vous contacteront pour finaliser votre intégration.\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
        "not_selected": (
            "Suite de votre candidature — {role_title}",
            "Bonjour {name},\n\nMerci pour le temps consacré au processus de recrutement pour le poste {role_title}. "
            "Nous avons finalement choisi un autre profil pour ce besoin, mais restons attentifs à vos futures candidatures.\n\n"
            "Cordialement,\nÉquipe Recrutement Doxa",
        ),
        "interview_invitation": (
            "Invitation à un entretien — {role_title}",
            "Bonjour {name},\n\nVous êtes invité(e) à un entretien ({interview_type}) avec {interviewer_role}.\n"
            "• Durée : {duration_minutes} minutes\n"
            "• Lieu / Lien : {location_or_link}\n"
            "• Préparation : {preparation}\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
        "schedule_change": (
            "Modification de votre entretien — {role_title}",
            "Bonjour {name},\n\nVotre créneau d'entretien pour le poste {role_title} a été mis à jour.\n"
            "• Nouveau créneau : {new_slot}\n"
            "• Type : {interview_type} avec {interviewer_role}\n"
            "• Durée : {duration_minutes} minutes · Lieu / Lien : {location_or_link}\n"
            "• Préparation : {preparation}\nL'ancien créneau a été libéré.\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
        "missing_documents": (
            "Documents complémentaires requis — {role_title}",
            "Bonjour {name},\n\nPour poursuivre l'étude de votre candidature au poste {role_title}, "
            "merci de nous transmettre les éléments suivants : {missing_items}.\n\nCordialement,\nÉquipe Recrutement Doxa",
        ),
    },
    "en": {
        "shortlisted": (
            "Application Update — {role_title}",
            "Hello {name},\n\nGood news: your application for {role_title} has been shortlisted. "
            "Our team will follow up shortly with next steps.\n\nBest regards,\nDoxa Recruitment Team",
        ),
        "rejected": (
            "Update on Your Application — {role_title}",
            "Hello {name},\n\nThank you for applying for {role_title}. "
            "After careful review, we will not be moving forward with your application at this stage.\n\n"
            "We wish you every success ahead.\n\nBest regards,\nDoxa Recruitment Team",
        ),
        "selected": (
            "Offer & Selection Update — {role_title}",
            "Hello {name},\n\nWe are pleased to inform you that you have been selected for {role_title}. "
            "HR will reach out shortly with next steps.\n\nBest regards,\nDoxa Recruitment Team",
        ),
        "not_selected": (
            "Update on Your Application — {role_title}",
            "Hello {name},\n\nThank you for your time during the {role_title} process. "
            "While we selected another profile for this opening, we appreciate your interest in Doxa.\n\n"
            "Best regards,\nDoxa Recruitment Team",
        ),
        "interview_invitation": (
            "Interview Invitation — {role_title}",
            "Hello {name},\n\nYou are invited to a {interview_type} interview with {interviewer_role}.\n"
            "• Duration: {duration_minutes} minutes\n"
            "• Location / Link: {location_or_link}\n"
            "• Preparation: {preparation}\n\nBest regards,\nDoxa Recruitment Team",
        ),
        "schedule_change": (
            "Updated Interview Schedule — {role_title}",
            "Hello {name},\n\nYour interview slot for {role_title} has been updated.\n"
            "• New slot: {new_slot}\n"
            "• Type: {interview_type} with {interviewer_role}\n"
            "• Duration: {duration_minutes} minutes · Location / Link: {location_or_link}\n"
            "• Preparation: {preparation}\nYour previous slot has been released.\n\nBest regards,\nDoxa Recruitment Team",
        ),
        "missing_documents": (
            "Additional Documents Requested — {role_title}",
            "Hello {name},\n\nTo continue reviewing your application for {role_title}, "
            "please share: {missing_items}.\n\nBest regards,\nDoxa Recruitment Team",
        ),
    },
}


class DraftCandidateMessage(ActionSpec):
    action_type = "draft_candidate_message"
    title = "Envoi de messages aux candidats"
    allowed_roles = {Role.recruiter, Role.internal_evaluator, Role.hr}
    required = ["kind", "candidates", "role_title"]
    slot_descriptions = {
        "kind": "type de message (shortlisted, rejected, selected, not_selected, interview_invitation, schedule_change, missing_documents)",
        "candidates": "liste des candidats (identifiant, nom, langue du CV)",
        "role_title": "intitulé du poste",
    }

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        kind = str(params.get("kind") or "").strip()
        if kind not in SUPPORTED_KINDS:
            return PrepareResult(status="invalid", message=f"Type de message non pris en charge : {kind}.")
        if not params.get("decision_confirmed", True):
            return PrepareResult(
                status="blocked",
                message="La décision sous-jacente doit être confirmée avant d'envoyer un message au candidat.",
            )
        candidates = params.get("candidates") or []
        if not isinstance(candidates, list) or not candidates:
            return PrepareResult(status="missing", message="Précisez au moins un candidat destinataire.")

        role_title = str(params.get("role_title") or "Doxa").strip()
        if kind in {"interview_invitation", "schedule_change"}:
            needed = ("interview_type", "interviewer_role", "duration_minutes", "location_or_link", "preparation")
            missing = [k for k in needed if not params.get(k)]
            if kind == "schedule_change" and not params.get("new_slot"):
                missing.append("new_slot")
            if missing:
                return PrepareResult(
                    status="missing",
                    message=f"Informations d'entretien manquantes : {', '.join(missing)}.",
                )
        if kind == "missing_documents" and not params.get("missing_items"):
            return PrepareResult(status="missing", message="Précisez la liste des documents manquants.")

        previews = []
        seen_ids = set()
        for item in candidates:
            cid = str(item.get("candidate_id") or "").strip()
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)
            lang = "en" if str(item.get("cv_language") or "fr").lower().startswith("en") else "fr"
            subj_tpl, body_tpl = _TEMPLATES[lang][kind]
            ctx = {
                "name": item.get("name") or cid,
                "role_title": role_title,
                "interview_type": params.get("interview_type", ""),
                "interviewer_role": params.get("interviewer_role", ""),
                "duration_minutes": params.get("duration_minutes", 45),
                "location_or_link": params.get("location_or_link", ""),
                "preparation": params.get("preparation", ""),
                "new_slot": params.get("new_slot", ""),
                "missing_items": params.get("missing_items", ""),
            }
            body = body_tpl.format(**ctx)
            magic_links = {}
            if kind in {"interview_invitation", "schedule_change"}:
                iid = str(item.get("interview_id") or params.get("interview_id") or "").strip()
                if iid:
                    magic_links = links(iid,cid)
                    footer = (
                        f"\n\n• Confirmer : {magic_links['confirm_url']}\n• Demander un autre créneau : {magic_links['reschedule_url']}"
                        if lang == "fr"
                        else f"\n\n• Confirm slot: {magic_links['confirm_url']}\n• Request another time: {magic_links['reschedule_url']}"
                    )
                    body += footer
            previews.append({
                "candidate_id": cid,
                "name": ctx["name"],
                "language": lang,
                "kind": kind,
                "subject": subj_tpl.format(**ctx),
                "body": body,
                **magic_links,
            })

        if not previews:
            return PrepareResult(status="missing", message="Aucun candidat valide fourni.")

        count = len(previews)
        summary = f"{count} message(s) préparé(s) ({kind}) — aucun envoi avant confirmation."
        card = PendingActionCard(
            action_id="pending",
            action_type=self.action_type,
            title=self.title,
            summary=summary,
            status=ActionStatus.awaiting_confirmation,
            rows=[
                CardRow(label=f"{m['name']} ({m['language'].upper()})", after=m["subject"], kind=kind)
                for m in previews
            ],
            effects=[f"Envoyer {count} notification(s) via le backend ({role_title})"],
            confirm_url="/actions/pending/confirm",
            cancel_url="/actions/pending/cancel",
        )
        return PrepareResult(
            status="ready",
            message=summary,
            preview={"count": count, "kind": kind, "role_title": role_title, "messages": previews},
            card=card,
        )

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        messages = action.preview.get("messages", [])
        result = backend.send_candidate_messages(user, messages, idempotency_key=action.id)
        count = result.get("sent_count", len(messages))
        card = ActionResultCard(
            action_id=action.id,
            action_type=self.action_type,
            status=ActionStatus.executed,
            title="Messages envoyés",
            message=f"{count} message(s) envoyé(s) via le backend.",
            details=[f"{m['name']} ({m['language'].upper()}) : {m['subject']}" for m in messages],
        )
        return result, card
