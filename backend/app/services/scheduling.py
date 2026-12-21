"""Deterministic scheduling rules for interviews (no LLM): working hours, availability coverage,
assessor suggestions and compatible slots. Pure functions: the callers load the facts.

All datetimes are timezone-aware; working hours are evaluated in the business timezone.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # Python weekday() order


def _clock(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


# Working hours come from the settings (WORK_DAYS, WORK_START, WORK_END).
# Default: Sunday to Thursday, 08:30-16:30.
_settings = get_settings()
WORKING_DAYS: frozenset[int] = frozenset(
    _DAY_NAMES.index(d.strip().lower()) for d in _settings.work_days.split(",") if d.strip()
)
WORK_START = _clock(_settings.work_start)
WORK_END = _clock(_settings.work_end)
SLOT_STEP_MINUTES = 30
SEARCH_HORIZON_DAYS = 14
DEFAULT_SLOT_LIMIT = 10

Interval = tuple[datetime, datetime]


def business_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().business_timezone)


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """Half-open intervals: an interview ending at 10:00 does not overlap one starting at 10:00."""
    return a_start < b_end and b_start < a_end


def merge(intervals: list[Interval]) -> list[Interval]:
    """Merge overlapping or touching intervals (two adjacent slots form one longer slot)."""
    out: list[Interval] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def covers(intervals: list[Interval], start: datetime, end: datetime) -> bool:
    return any(s <= start and end <= e for s, e in merge(intervals))


def subtract(intervals: list[Interval], start: datetime, end: datetime) -> list[Interval]:
    """Remove [start, end) from each interval, splitting where needed."""
    out: list[Interval] = []
    for s, e in intervals:
        if not overlaps(s, e, start, end):
            out.append((s, e))
            continue
        if s < start:
            out.append((s, start))
        if end < e:
            out.append((end, e))
    return out


def within_working_hours(start: datetime, end: datetime) -> bool:
    tz = business_tz()
    ls, le = start.astimezone(tz), end.astimezone(tz)
    return (
        ls.date() == le.date()
        and ls.weekday() in WORKING_DAYS
        and ls.time() >= WORK_START
        and le.time() <= WORK_END
        and end > start
    )


def working_hours_label() -> str:
    fr = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    days = sorted(WORKING_DAYS, key=lambda d: (d + 1) % 7)  # week starts on Sunday
    return f"{fr[days[0]]}-{fr[days[-1]]}, {WORK_START:%H:%M}-{WORK_END:%H:%M}"


def week_bounds(moment: datetime) -> Interval:
    """The Sunday-to-Sunday week (business timezone) containing the moment, tz-aware."""
    tz = business_tz()
    local = moment.astimezone(tz)
    days_since_sunday = (local.weekday() + 1) % 7
    sunday = datetime.combine(local.date() - timedelta(days=days_since_sunday), time(0), tz)
    return sunday, sunday + timedelta(days=7)


# ---- assessor suggestions ----


@dataclass
class AssessorFacts:
    """What is known about one assessor for one (skill, slot) question."""

    user_id: int
    public_id: str
    full_name: str
    level: int | None  # level in the requested skill, None if he does not have it
    availability: list[Interval] = field(default_factory=list)
    busy: list[tuple[datetime, datetime, str]] = field(default_factory=list)  # (s, e, interview)
    week_load: int = 0  # interviews in the week of the slot


@dataclass
class Suggestion:
    facts: AssessorFacts
    eligible: bool
    reasons: list[str]


def _hhmm(d: datetime) -> str:
    return d.astimezone(business_tz()).strftime("%H:%M")


def evaluate_assessor(f: AssessorFacts, skill_label: str, start: datetime, end: datetime):
    """Eligibility and human-readable reasons, in French (shown in the planning screen)."""
    reasons: list[str] = []
    eligible = True
    if f.level is None:
        eligible = False
        reasons.append(f"Ne possède pas la compétence « {skill_label} »")
    else:
        reasons.append(f"Niveau {f.level}/5 en « {skill_label} »")
    if covers(f.availability, start, end):
        reasons.append("Disponible sur tout le créneau")
    else:
        eligible = False
        reasons.append("Indisponible sur tout ou partie du créneau")
    clash = next((b for b in f.busy if overlaps(b[0], b[1], start, end)), None)
    if clash:
        eligible = False
        reasons.append(f"Déjà en entretien de {_hhmm(clash[0])} à {_hhmm(clash[1])}")
    reasons.append(f"{f.week_load} entretien(s) cette semaine")
    return Suggestion(f, eligible, reasons)


def rank_suggestions(
    facts: list[AssessorFacts], skill_label: str, start: datetime, end: datetime
) -> tuple[list[Suggestion], list[Suggestion]]:
    """Eligible assessors ranked by skill level (desc), then lowest weekly workload, then name;
    plus the ineligible ones with the reason they were excluded."""
    evaluated = [evaluate_assessor(f, skill_label, start, end) for f in facts]
    eligible = sorted(
        (s for s in evaluated if s.eligible),
        key=lambda s: (
            -(s.facts.level or 0),
            s.facts.week_load,
            s.facts.full_name,
            s.facts.public_id,
        ),
    )
    excluded = sorted(
        (s for s in evaluated if not s.eligible),
        key=lambda s: (s.facts.full_name, s.facts.public_id),
    )
    return eligible, excluded


# ---- compatible slots ----


def _round_up(moment: datetime, minutes: int) -> datetime:
    moment = moment.replace(second=0, microsecond=0)
    extra = moment.minute % minutes
    return moment + timedelta(minutes=(minutes - extra) % minutes)


def compatible_slots(
    *,
    availabilities: list[list[Interval]],
    busy: list[list[Interval]],
    candidate_busy: list[Interval],
    duration_minutes: int,
    start_from: datetime,
    horizon_days: int = SEARCH_HORIZON_DAYS,
    step_minutes: int = SLOT_STEP_MINUTES,
    limit: int = DEFAULT_SLOT_LIMIT,
) -> list[Interval]:
    """Next free slots common to every selected assessor (one list entry per assessor), inside
    working hours: covered by each one's availability, clear of their booked interviews and
    none of the candidate's."""
    tz = business_tz()
    duration = timedelta(minutes=duration_minutes)
    earliest = _round_up(start_from, step_minutes)
    first_day: date = earliest.astimezone(tz).date()
    out: list[Interval] = []
    for offset in range(horizon_days + 1):
        day = first_day + timedelta(days=offset)
        if day.weekday() not in WORKING_DAYS:
            continue
        cursor = datetime.combine(day, WORK_START, tz)
        day_end = datetime.combine(day, WORK_END, tz)
        while cursor + duration <= day_end:
            s, e = cursor, cursor + duration
            cursor += timedelta(minutes=step_minutes)
            if s < earliest:
                continue
            if not all(covers(av, s, e) for av in availabilities):
                continue
            if any(overlaps(bs, be, s, e) for b in busy for bs, be in b):
                continue
            if any(overlaps(bs, be, s, e) for bs, be in candidate_busy):
                continue
            out.append((s, e))
            if len(out) >= limit:
                return out
    return out
