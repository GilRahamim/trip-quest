"""Candidate lists for the agents (only real data-world items). Deterministic, no LLM."""
from trip_team.world import World, d, dow, hhmm, hours_for, tmin


def transport_options(world: World, dest: str, date, direction: str) -> list:
    """Transport of `dest` in `direction` that operates on `date` (str or date)."""
    day = dow(d(date) if isinstance(date, str) else date)
    return [dict(t) for t in world.transport.values()
            if t["city"] == dest and t["direction"] == direction and day in t["days"]]


def hotel_options(world: World, dest: str) -> list:
    return [{"id": h["id"], "name": h["name"], "steps": h["steps"], "quiet": h["quiet"],
             "prices": dict(h["room_price_per_night"])}
            for h in world.hotels.values() if h["city"] == dest]


def activity_slots(world: World, dest: str, date) -> list:
    """Activities of `dest` open on `date`, with open/close after hours_override."""
    day = dow(d(date) if isinstance(date, str) else date)
    out = []
    for a in world.acts.values():
        if a["city"] != dest or day not in a["days"]:
            continue
        o, c = hours_for(a, day)
        out.append({"id": a["id"], "name": a["name"], "open": o, "close": c,
                    "duration_min": a["duration_min"], "price_pp": a["price_pp"],
                    "steps": a["steps"], "vegetarian_ok": a["vegetarian_ok"],
                    "quiet": a["quiet"], "category": a["category"]})
    return out


def day_windows(world: World, scn: dict, dest: str, logistics: dict) -> dict:
    """date -> (earliest start, latest end) for the group.

    First day: latest arrival + transfer. Last day: earliest return depart - buffer - transfer.
    Middle days: whole day. Missing transport picks leave that edge open.
    """
    from trip_team.world import trip_dates
    rules = world.rules
    transfer = rules["destinations"][dest]["transfer_min"]
    first, last = 0, 24 * 60 - 1
    for tr in logistics.get("transport", []):
        t = world.transport.get(tr.get("transport_id"))
        if not t or t["city"] != dest:
            continue
        if t["direction"] == "outbound":
            first = max(first, tmin(t["arrive"]) + transfer)
        else:
            buf = (rules["timing"]["flight_checkin_buffer_min"] if t["mode"] == "flight"
                   else rules["timing"]["bus_buffer_min"])
            last = min(last, tmin(t["depart"]) - buf - transfer)
    dates = trip_dates(scn)
    out = {}
    for i, day in enumerate(dates):
        lo = hhmm(first) if i == 0 else "00:00"
        hi = hhmm(last) if i == len(dates) - 1 else hhmm(24 * 60 - 1)
        out[day.isoformat()] = (lo, hi)
    return out
