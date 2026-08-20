"""
Gesetzliche Feiertage in Deutschland und Arbeitstagsberechnung.

Muss deckungsgleich mit `src/utils/germanHolidays.ts` im Frontend bleiben —
sonst zeigt die Vorschau im Antragsformular andere Tage an als der Server
am Ende speichert.

Die beweglichen Feiertage hängen alle am Ostersonntag (anonyme gregorianische
Osterformel), deshalb kommt das Modul ohne gepflegte Feiertagstabelle aus.
"""
from datetime import date, timedelta
from functools import lru_cache
from typing import Dict, Optional

# Standort des Unternehmens: Hamburg.
DEFAULT_STATE = "HH"

ALL_STATES = (
    "BW", "BY", "BE", "BB", "HB", "HH", "HE", "MV",
    "NI", "NW", "RP", "SL", "SN", "ST", "SH", "TH",
)

# (Name, fixes Datum als (Monat, Tag) oder None, Osterabstand oder None,
#  Bundesländer oder None für bundesweit, Startjahr oder None)
_RULES = (
    ("Neujahr", (1, 1), None, None, None),
    ("Heilige Drei Könige", (1, 6), None, ("BW", "BY", "ST"), None),
    ("Internationaler Frauentag", (3, 8), None, ("BE",), 2019),
    ("Internationaler Frauentag", (3, 8), None, ("MV",), 2023),
    ("Karfreitag", None, -2, None, None),
    ("Ostermontag", None, 1, None, None),
    ("Tag der Arbeit", (5, 1), None, None, None),
    ("Christi Himmelfahrt", None, 39, None, None),
    ("Pfingstmontag", None, 50, None, None),
    ("Fronleichnam", None, 60, ("BW", "BY", "HE", "NW", "RP", "SL"), None),
    ("Mariä Himmelfahrt", (8, 15), None, ("SL",), None),
    ("Weltkindertag", (9, 20), None, ("TH",), 2019),
    ("Tag der Deutschen Einheit", (10, 3), None, None, None),
    ("Reformationstag", (10, 31), None, ("BB", "MV", "SN", "ST", "TH"), None),
    # In den vier Nordländern erst seit 2018 gesetzlicher Feiertag.
    ("Reformationstag", (10, 31), None, ("HB", "HH", "NI", "SH"), 2018),
    ("Allerheiligen", (11, 1), None, ("BW", "BY", "NW", "RP", "SL"), None),
    ("1. Weihnachtstag", (12, 25), None, None, None),
    ("2. Weihnachtstag", (12, 26), None, None, None),
)


def easter_sunday(year: int) -> date:
    """Ostersonntag nach der anonymen gregorianischen Osterformel."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=128)
def holidays_for_year(year: int, state: str = DEFAULT_STATE) -> Dict[date, str]:
    """Alle gesetzlichen Feiertage eines Jahres als {date: Name}."""
    easter = easter_sunday(year)
    result: Dict[date, str] = {}

    for name, fixed, offset, states, from_year in _RULES:
        if states and state not in states:
            continue
        if from_year and year < from_year:
            continue
        day = date(year, fixed[0], fixed[1]) if fixed else easter + timedelta(days=offset)
        result[day] = name

    return result


def holiday_name(day: date, state: str = DEFAULT_STATE) -> Optional[str]:
    """Name des Feiertags oder None."""
    return holidays_for_year(day.year, state).get(day)


def is_holiday(day: date, state: str = DEFAULT_STATE) -> bool:
    return holiday_name(day, state) is not None


def is_working_day(day: date, state: str = DEFAULT_STATE) -> bool:
    """Mo–Fr und kein gesetzlicher Feiertag."""
    return day.weekday() < 5 and not is_holiday(day, state)


def count_working_days(
    start: date,
    end: date,
    half_start: bool = False,
    half_end: bool = False,
    state: str = DEFAULT_STATE,
) -> float:
    """
    Arbeitstage im Zeitraum, beide Enden inklusive.

    `half_start` / `half_end` ziehen je einen halben Tag ab — aber nur, wenn
    der jeweilige Rand überhaupt ein Arbeitstag ist. Ein halber Tag auf einem
    Samstag oder Feiertag darf das Ergebnis nicht verfälschen.
    """
    if not start or not end or end < start:
        return 0.0

    days = 0.0
    cursor = start
    while cursor <= end:
        if is_working_day(cursor, state):
            days += 1.0
        cursor += timedelta(days=1)

    if days <= 0:
        return 0.0

    if half_start and is_working_day(start, state):
        days -= 0.5
    # Bei einem eintägigen Zeitraum darf nicht zweimal abgezogen werden.
    if half_end and start != end and is_working_day(end, state):
        days -= 0.5

    return max(0.0, round(days, 1))
