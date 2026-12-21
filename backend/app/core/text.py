import re
import unicodedata


def normalize_name(value: str) -> str:
    """Normalized skill/name key: accents removed, case folded, spaces collapsed.
    Matching on this key is exact; there is no fuzzy or semantic matching."""
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped).strip().casefold()
