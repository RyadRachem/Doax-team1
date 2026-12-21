"""All email text, in French, in one place."""

from app.services.missing import MissingItem


def missing_attributes(
    object_label: str, object_ref: str, missing: list[MissingItem]
) -> tuple[str, str]:
    subject = f"Doxa : informations manquantes ({object_label})"
    lines = "\n".join(f"  - {m.label_fr}" for m in missing)
    body = (
        "Bonjour,\n\n"
        f"Votre soumission ({object_label}, réf. {object_ref}) n'a pas pu être enregistrée "
        "car les éléments suivants sont manquants :\n\n"
        f"{lines}\n\n"
        "Merci de compléter le brouillon puis de soumettre à nouveau.\n\n"
        "Doxa"
    )
    return subject, body


# ---- Stage 7: interviews ----

INTERVIEW_TYPE_FR = {
    "hr": "Entretien RH",
    "technical": "Entretien technique",
    "situational": "Mise en situation",
    "manager": "Entretien avec le responsable",
}

PREPARATION_FR = {
    "hr": "Préparez une présentation de votre parcours et de vos motivations.",
    "technical": "Préparez-vous à détailler vos projets et vos choix techniques.",
    "situational": "Un cas pratique vous sera proposé : prévoyez de quoi prendre des notes.",
    "manager": "Préparez vos questions sur le poste, l'équipe et les objectifs.",
}


def _interview_block(iv: dict) -> str:
    """iv: {type, date, start, end, location, preparation, assessors: [(name, skill)],
    confirm_url, reschedule_url}"""
    people = "\n".join(f"    - {name} ({skill})" for name, skill in iv["assessors"])
    return (
        f"  {INTERVIEW_TYPE_FR[iv['type']]}\n"
        f"  Date : {iv['date']}, de {iv['start']} à {iv['end']}\n"
        f"  Lieu ou lien : {iv['location']}\n"
        f"  Vous rencontrerez :\n{people}\n"
        f"  À préparer : {iv.get('preparation') or PREPARATION_FR[iv['type']]}\n"
        f"  Confirmer votre présence : {iv['confirm_url']}\n"
        f"  Demander un autre horaire : {iv['reschedule_url']}\n"
    )


def interview_invitation(candidate_name: str, job_title: str, iv: dict) -> tuple[str, str]:
    subject = f"Doxa : invitation à un entretien ({job_title})"
    body = (
        f"Bonjour {candidate_name},\n\n"
        f"Dans le cadre de votre candidature au poste « {job_title} », "
        "nous avons le plaisir de vous inviter à un entretien :\n\n"
        f"{_interview_block(iv)}\n"
        "Merci de confirmer votre présence à l'aide du lien ci-dessus.\n\n"
        "Doxa"
    )
    return subject, body


def interviews_rescheduled(
    candidate_name: str, job_title: str, interviews: list[dict]
) -> tuple[str, str]:
    subject = f"Doxa : nouvel horaire pour votre entretien ({job_title})"
    blocks = "\n".join(_interview_block(iv) for iv in interviews)
    body = (
        f"Bonjour {candidate_name},\n\n"
        f"Votre entretien pour le poste « {job_title} » a dû être déplacé. "
        "Voici le nouvel horaire, qui remplace le précédent :\n\n"
        f"{blocks}\n"
        "Merci de confirmer à nouveau votre présence à l'aide du lien ci-dessus.\n\n"
        "Doxa"
    )
    return subject, body


def evaluation_reminder(assessor_name: str, candidate_name: str, when: str) -> tuple[str, str]:
    subject = "Doxa : évaluation en attente"
    body = (
        f"Bonjour {assessor_name},\n\n"
        f"Votre rapport d'évaluation pour l'entretien avec {candidate_name} ({when}) "
        "n'a pas encore été soumis. Merci de le compléter et de le soumettre.\n\n"
        "Doxa"
    )
    return subject, body


def candidate_reminder(candidate_name: str, job_title: str, iv: dict) -> tuple[str, str]:
    subject = f"Doxa : rappel de votre entretien demain ({job_title})"
    body = (
        f"Bonjour {candidate_name},\n\n"
        f"Nous vous rappelons votre entretien pour le poste « {job_title} » :\n\n"
        f"{_interview_block(iv)}\n"
        "À très bientôt.\n\n"
        "Doxa"
    )
    return subject, body
