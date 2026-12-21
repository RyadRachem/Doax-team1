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
