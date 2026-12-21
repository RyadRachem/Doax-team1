"""English candidate e-mails (CV in English). Same blocks as templates_fr."""

INTERVIEW_TYPE_EN = {
    "hr": "HR interview",
    "technical": "Technical interview",
    "situational": "Situational exercise",
    "manager": "Interview with the hiring manager",
}

PREPARATION_EN = {
    "hr": "Prepare a short presentation of your background and motivation.",
    "technical": "Be ready to walk through your projects and technical choices.",
    "situational": "A practical case will be given: bring something to take notes.",
    "manager": "Prepare your questions about the role, the team and the goals.",
}


def _interview_block(iv: dict) -> str:
    people = "\n".join(f"    - {name} ({skill})" for name, skill in iv["assessors"])
    return (
        f"  {INTERVIEW_TYPE_EN[iv['type']]}\n"
        f"  Date: {iv['date']}, {iv['start']} to {iv['end']} (Algiers time)\n"
        f"  Place or link: {iv['location']}\n"
        f"  You will meet:\n{people}\n"
        f"  To prepare: {iv.get('preparation') or PREPARATION_EN[iv['type']]}\n"
        f"  Confirm my slot: {iv['confirm_url']}\n"
        f"  Request another time: {iv['reschedule_url']}\n"
    )


def interview_invitation(candidate_name: str, job_title: str, iv: dict) -> tuple[str, str]:
    subject = f"Doxa: interview invitation ({job_title})"
    body = (
        f"Dear {candidate_name},\n\n"
        f'Following your application for the position "{job_title}", '
        "we are pleased to invite you to an interview:\n\n"
        f"{_interview_block(iv)}\n"
        "Please confirm your attendance with the link above.\n\n"
        "Doxa"
    )
    return subject, body


def interviews_rescheduled(
    candidate_name: str, job_title: str, interviews: list[dict]
) -> tuple[str, str]:
    subject = f"Doxa: new time for your interview ({job_title})"
    blocks = "\n".join(_interview_block(iv) for iv in interviews)
    body = (
        f"Dear {candidate_name},\n\n"
        f'Your interview for the position "{job_title}" had to be moved. '
        "Here is the new schedule, replacing the previous one:\n\n"
        f"{blocks}\n"
        "Please confirm your attendance again using the link above.\n\n"
        "Doxa"
    )
    return subject, body


def candidate_reminder(candidate_name: str, job_title: str, iv: dict) -> tuple[str, str]:
    subject = f"Doxa: reminder of your interview tomorrow ({job_title})"
    body = (
        f"Dear {candidate_name},\n\n"
        f'This is a reminder of your interview for the position "{job_title}":\n\n'
        f"{_interview_block(iv)}\n"
        "See you soon.\n\n"
        "Doxa"
    )
    return subject, body
