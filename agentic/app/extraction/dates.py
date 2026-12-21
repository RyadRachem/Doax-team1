"""Only parse explicit dates. Never supply today's date for a missing end."""
import re

MONTHS = (
    "jan january janvier janv", "feb february febr fév févr février fev fevr fevrier",
    "mar march mars", "apr april avr avril", "may mai", "jun june juin",
    "jul july juil juillet", "aug august août aout", "sep sept september septembre",
    "oct october octobre", "nov november novembre", "dec december déc décembre decembre",
)
MONTH = {alias: i for i, group in enumerate(MONTHS, 1) for alias in group.split()}
_MONTH = r"(?:" + "|".join(MONTH) + r")\.?"
_YEAR = r"(?:19|20)\d\d"
_DATE = rf"(?:(?:{_MONTH}\s+|(?:0?[1-9]|1[0-2])/)?{_YEAR}|{_YEAR}-(?:0[1-9]|1[0-2]))"
RANGE = re.compile(
    rf"(?<!\w)(?P<start>{_DATE}|{_MONTH})\s*(?:[–—-]|\bto\b|à)\s*"
    rf"(?P<end>{_DATE}|present|présent|aujourd['’]hui|en cours|current)\s*$", re.I
)
TRAILING_DATE = re.compile(rf"(?<!\w){_DATE}$", re.I)


def _date(value: str) -> str:
    if re.fullmatch(r"\d{4}(-\d{2})?", value):
        return value
    month, year = re.split(r"[/\s]", value)
    number = int(month) if month.isdigit() else MONTH[month.lower().rstrip(".")]
    return f"{year}-{number:02}"


def interval(match: re.Match) -> tuple[str | None, str | None]:
    left, right = match.group("start", "end")
    end = _date(right) if re.search(r"\d", right) else "present"
    if re.fullmatch(_MONTH, left, re.I):
        if len(end) != 7:
            return None, end
        left += " " + end[:4]
    start = _date(left)
    # Compare at the shared precision, so 2021-08 to 2021 isn't reversed.
    precision = min(len(start), len(end))
    if end != "present" and start[:precision] > end[:precision]:
        return None, None
    return start, end
