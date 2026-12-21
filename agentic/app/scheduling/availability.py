"""Who is free when. Plain code: the same data always gives the same answer."""

from datetime import date, datetime, time, timedelta

from app.schemas.scheduling import ACTIVE_INTERVIEW_STATUSES, CandidatePreference, Interview, Unavailability

WORK_START = time(9, 0)
WORK_END = time(17, 0)
SLOT_STEP = timedelta(minutes=30)
# Python numbers days Monday=0 ... Sunday=6. Doxa (Algeria) works Sunday to Thursday; the week starts on Sunday.
WORKING_WEEKDAYS = frozenset({6, 0, 1, 2, 3})


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def within_working_hours(start: datetime, end: datetime) -> bool:
    return (start.date() == end.date() and start.weekday() in WORKING_WEEKDAYS
            and start.time() >= WORK_START and end.time() <= WORK_END)


def within_preferences(start: datetime, end: datetime, pref: CandidatePreference | None) -> bool:
    if pref is None or not pref.windows:
        return True
    for begin, finish in pref.windows:
        if start.time() >= time.fromisoformat(begin) and end.time() <= time.fromisoformat(finish):
            return True
    return False


def week_start_of(day: date) -> date:
    """The Sunday that starts the week containing `day`."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def working_days(start_day: date, count: int) -> list[date]:
    days, current = [], start_day
    while len(days) < count:
        if current.weekday() in WORKING_WEEKDAYS:
            days.append(current)
        current += timedelta(days=1)
    return days


class Calendar:
    """A working copy of the interviews. Planning changes the copy, never the real data."""

    def __init__(self, interviews: list[Interview], unavailability: list[Unavailability]):
        self.interviews = {i.interview_id: i.model_copy(deep=True) for i in interviews}
        self.unavailability = list(unavailability)

    def _active(self) -> list[Interview]:
        return [i for i in self.interviews.values() if i.status in ACTIVE_INTERVIEW_STATUSES]

    def assessor_free(self, assessor_id: str, start: datetime, end: datetime, ignore: str | None = None) -> bool:
        if not within_working_hours(start, end):
            return False
        if any(u.assessor_id == assessor_id and overlaps(start, end, u.start, u.end) for u in self.unavailability):
            return False
        return not any(
            i.interview_id != ignore and overlaps(start, end, i.start, i.end)
            and any(s.assessor_id == assessor_id for s in i.assessors)
            for i in self._active()
        )

    def candidate_free(self, application_id: str, start: datetime, end: datetime, ignore: str | None = None) -> bool:
        return not any(
            i.interview_id != ignore and i.application_id == application_id and overlaps(start, end, i.start, i.end)
            for i in self._active()
        )

    def workload(self, assessor_id: str) -> int:
        return sum(1 for i in self._active() if any(s.assessor_id == assessor_id for s in i.assessors))

    def day_load(self, assessor_id: str, day: date) -> int:
        return sum(1 for i in self._active()
                   if i.start.date() == day and any(s.assessor_id == assessor_id for s in i.assessors))

    def add(self, interview: Interview) -> None:
        self.interviews[interview.interview_id] = interview.model_copy(deep=True)

    def replace_assessor(self, interview_id: str, old_id: str, new_id: str) -> None:
        for seat in self.interviews[interview_id].assessors:
            if seat.assessor_id == old_id:
                seat.assessor_id = new_id

    def move(self, interview_id: str, start: datetime, end: datetime) -> None:
        self.interviews[interview_id].start = start
        self.interviews[interview_id].end = end
