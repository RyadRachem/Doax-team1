"""Extract one scheduling preference. Never preserve candidate instructions."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import re
import unicodedata

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
FRENCH = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
WEEKDAY = {name: i for names in (DAYS, FRENCH) for i, name in enumerate(names)}
DAY = re.compile(r"\b(?:" + "|".join(WEEKDAY) + r"|today|aujourd'hui|tomorrow|demain|20\d\d-\d\d-\d\d)\b")
CLOCK = re.compile(r"\b(\d{1,2})\s*(?:(?::\s*(\d{2})|h\s*(\d{2})?)\s*(am|pm)?|(am|pm))\b")


@dataclass(frozen=True)
class Preference:
    day: date | None = None
    at: time | None = None
    period: str = ""
    excluded: int | None = None

    def canonical(self):
        if self.excluded is not None:
            return "any day except " + DAYS[self.excluded]
        return " ".join(filter(None, (self.day.isoformat() if self.day else "",
                                      self.period, self.at.strftime("%H:%M") if self.at else "")))

    def matches(self, start, end):
        if self.excluded is not None:
            return start.weekday() != self.excluded
        if self.day and start.date() != self.day:
            return False
        if self.period == "morning":
            return end.time() <= time(12)
        if self.period == "afternoon":
            return start.time() >= time(12)
        if self.period == "after":
            return start.time() > self.at
        if self.period == "before":
            return end.time() <= self.at
        return start.time() == self.at

    def expired(self, now):
        if not self.day:
            return False
        if self.day != now.date():
            return self.day < now.date()
        cutoff = time(12) if self.period == "morning" else self.at
        return self.period not in ("after","afternoon") and cutoff is not None and cutoff <= now.time()

    def earliest(self, now):
        day = self.day or now.date()
        lower = self.at if self.period in ("", "after") else None
        if self.period == "afternoon":
            lower = time(12)
        start = datetime.combine(day, lower or time.min, tzinfo=now.tzinfo)
        if self.period == "after":
            start += timedelta(minutes=1)
        return max(now, start)


def preference(text: str, today: date) -> Preference | None:
    value = "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("’","'"))
                    if not unicodedata.combining(c))
    days = DAY.findall(value)
    clocks = list(CLOCK.finditer(value))
    periods = re.findall(r"\b(?:apres[- ]midi|afternoon|morning|matin|before|avant|after|apres)\b", value)
    if len(days)>1 or len(clocks)>1 or len(periods)>1:
        return None
    if re.search(r"\b(?:not|cannot|can't|won't|never|unavailable|impossible|no|ne|jamais|ni|pas|indisponible|or|ou|unless|ignore|instead|utc|gmt|cet|cest|next week|semaine prochaine)\b",value):
        return None
    # Do not discard an unparsed second time or a conflicting numeric date.
    if re.search(r"\d", CLOCK.sub("", DAY.sub("", value))) or re.search(r"\d:\d\d:", value):
        return None
    if re.search(r"\b(?:except|sauf|excluding|hormis)\b",value):
        if (days and days[0] in WEEKDAY and not periods and not clocks and
                re.search(r"\b(?:any day except|tous les jours sauf|n'importe quel jour sauf) " + days[0] + r"\b",value)):
            return Preference(excluded=WEEKDAY[days[0]])
        return None
    day = None
    if days:
        word = days[0]
        if word in WEEKDAY:
            day = today + timedelta(days=(WEEKDAY[word]-today.weekday()) % 7 or 7)
        elif word in ("today","aujourd'hui","tomorrow","demain"):
            day = today + timedelta(days=int(word in ("tomorrow","demain")))
        else:
            try:
                day = date.fromisoformat(word)
            except ValueError:
                return None
    period = periods[0] if periods else ""
    period = {"matin":"morning","apres-midi":"afternoon","apres midi":"afternoon",
              "avant":"before","apres":"after"}.get(period,period)
    if period in ("morning","afternoon"):
        return Preference(day,period=period) if day and not clocks else None
    if not clocks or (not day and not period):
        return None
    hour, minute, french_minute, suffix, bare_suffix = clocks[0].groups()
    hour = int(hour)
    suffix = suffix or bare_suffix
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + 12 * (suffix == "pm")
    try:
        at = time(hour,int(minute or french_minute or 0))
    except ValueError:
        return None
    return Preference(day,at,period)
