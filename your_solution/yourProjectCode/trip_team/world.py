"""World loader and small pure helpers (read-only view of instructions_and_data)."""
import calendar
import json
from dataclasses import dataclass
from datetime import date, timedelta

from trip_team.paths import DATA_DIR, SCENARIOS_DIR

_DOW = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _load(path) -> object:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@dataclass(frozen=True)
class World:
    rules: dict
    transport: dict
    hotels: dict
    acts: dict

    @classmethod
    def load(cls) -> "World":
        return cls(
            rules=_load(DATA_DIR / "rules.json"),
            transport={t["id"]: t for t in _load(DATA_DIR / "transport.json")},
            hotels={h["id"]: h for h in _load(DATA_DIR / "hotels.json")},
            acts={a["id"]: a for a in _load(DATA_DIR / "activities.json")},
        )


def load_scenario(sid: str) -> dict:
    return _load(SCENARIOS_DIR / f"{sid}.json")


def d(s: str) -> date:
    return date.fromisoformat(s)


def dow(day: date) -> str:
    return _DOW[day.weekday()]


def tmin(hhmm_str: str) -> int:
    h, m = hhmm_str.split(":")
    return int(h) * 60 + int(m)


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def add_months(day: date, n: int) -> date:
    y, m = divmod(day.month - 1 + n, 12)
    y += day.year
    m += 1
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def trip_dates(scn: dict) -> list:
    start, end = d(scn["trip"]["start_date"]), d(scn["trip"]["end_date"])
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def hours_for(act: dict, day: str) -> tuple:
    o = act.get("hours_override", {}).get(day)
    return (o[0], o[1]) if o else (act["open"], act["close"])
