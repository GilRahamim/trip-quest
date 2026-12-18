"""Destination screening: lower-bound cost and hard blockers per destination. No LLM."""
from itertools import combinations

from pydantic import BaseModel

from trip_team.checks import Violation
from trip_team.world import World, add_months, d, trip_dates


class DestinationScreen(BaseModel):
    dest: str
    allowed: bool
    blockers: list[Violation]
    min_total: int
    min_by_traveler: dict[str, int]
    blocking_travelers: list[str]


def _partitions(items: list):
    """All partitions of items into groups of size 1 or 2."""
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for p in _partitions(rest):
        yield [(first,)] + p
    for k in range(len(rest)):
        other = rest[k]
        for p in _partitions(rest[:k] + rest[k + 1:]):
            yield [(first, other)] + p


def _cheapest_ticket(world, dest, date, direction):
    prices = [t["price_pp"] for t in world.transport.values()
              if t["city"] == dest and t["direction"] == direction
              and ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][date.weekday()] in t["days"]]
    return min(prices) if prices else None


def _room_cost(world, dest, occ_steps: list, size: int, nights: int):
    """Cheapest hotel room (price for the stay) fitting every occupant's max_steps."""
    rtype = "single" if size == 1 else "double"
    best = None
    for h in world.hotels.values():
        if h["city"] != dest or rtype not in h["room_price_per_night"]:
            continue
        if any(ms is not None and h["steps"] > ms for ms in occ_steps):
            continue
        p = h["room_price_per_night"][rtype] * nights
        if best is None or p < best:
            best = p
    return best


def _lodging_shares(world, dest, travelers: list, nights: int):
    """Returns (min_total_lodging, {t: min personal lodging share}) or (None, {}) if impossible."""
    ids = [t["id"] for t in travelers]
    ms = {t["id"]: t["max_steps"] for t in travelers}
    best_total = None
    best_share = {i: None for i in ids}
    for part in _partitions(ids):
        costs = [_room_cost(world, dest, [ms[i] for i in room], len(room), nights) for room in part]
        if any(c is None for c in costs):
            continue
        total = sum(costs)
        if best_total is None or total < best_total:
            best_total = total
        for room, c in zip(part, costs):
            for i in room:
                s = c / len(room)
                if best_share[i] is None or s < best_share[i]:
                    best_share[i] = s
    if best_total is None:
        return None, {}
    return best_total, best_share


def screen(world: World, scn: dict, relax: set = frozenset(), travelers: list = None) -> list:
    rules = world.rules
    start, end = d(scn["trip"]["start_date"]), d(scn["trip"]["end_date"])
    nights = (end - start).days
    days = len(trip_dates(scn))
    pool = [t for t in scn["travelers"] if travelers is None or t["id"] in travelers]
    names = {t["id"]: t["name"] for t in scn["travelers"]}
    out = []
    for dest in scn["destinations_allowed"]:
        dinfo = rules["destinations"][dest]
        blockers: list = []
        blocking: list = []

        if scn.get("abroad_only") and not dinfo["abroad"] and "abroad_only" not in relax:
            blockers.append(Violation(code="abroad_only", agent="travel_agent",
                                      message_he=f'התרחיש דורש יעד בחו"ל, ו{dinfo["name"]} נמצאת בישראל'))

        pr = dinfo.get("passport")
        if pr and "passport" not in relax:
            for t in pool:
                exp = d(t["passport_expires"])
                if pr["type"] == "schengen":
                    need = add_months(end, pr["min_validity_months_after_departure"])
                    msg = f'הדרכון של {t["name"]} תקף עד {exp}, ובאתונה צריך תוקף עד {need} לפחות'
                else:
                    need = end
                    msg = f'הדרכון של {t["name"]} פג ב-{exp}, לפני סוף הטיול ({end})'
                if exp < need:
                    blockers.append(Violation(code="passport", agent="travel_agent",
                                              message_he=msg, traveler_id=t["id"]))
                    blocking.append(t["id"])

        out_p, ret_p = _cheapest_ticket(world, dest, start, "outbound"), _cheapest_ticket(world, dest, end, "return")
        lodging_total, shares = _lodging_shares(world, dest, pool, nights)
        if out_p is None or ret_p is None or lodging_total is None:
            why = "אין תחבורה פעילה בתאריכי הטיול" if out_p is None or ret_p is None else \
                "אין שילוב חדרים מתאים למגבלות המדרגות"
            blockers.append(Violation(code="destination", agent="travel_agent",
                                      message_he=f'{dinfo["name"]}: {why}'))
            out.append(DestinationScreen(dest=dest, allowed=False, blockers=blockers,
                                         min_total=10**9, min_by_traveler={}, blocking_travelers=blocking))
            continue

        doc_fee = sum(rules["documents"][x]["fee_pp_ils"] for x in dinfo["documents"])
        local = dinfo["local_transport_pp_per_day"] * days
        fixed_pp = out_p + ret_p + doc_fee + local
        min_total = round(fixed_pp * len(pool) + lodging_total)
        min_by = {t["id"]: round(fixed_pp + shares[t["id"]]) for t in pool}

        if "budget" not in relax:
            if min_total > scn["group_budget_ils"]:
                blockers.append(Violation(
                    code="budget", agent="either",
                    message_he=f'המינימום האפשרי ב{dinfo["name"]} הוא {min_total}, מעל התקציב הקבוצתי {scn["group_budget_ils"]}'))
            for t in pool:
                cap = t["personal_budget_ils"]
                if cap is not None and min_by[t["id"]] > cap:
                    blockers.append(Violation(
                        code="personal_budget", agent="either", traveler_id=t["id"],
                        message_he=f'המינימום האישי של {names[t["id"]]} ב{dinfo["name"]} הוא {min_by[t["id"]]}, מעל התקרה שלו/ה ({cap})'))
                    blocking.append(t["id"])

        out.append(DestinationScreen(dest=dest, allowed=not blockers, blockers=blockers,
                                     min_total=min_total, min_by_traveler=min_by,
                                     blocking_travelers=list(dict.fromkeys(blocking))))
    out.sort(key=lambda s: s.min_total)
    return out
