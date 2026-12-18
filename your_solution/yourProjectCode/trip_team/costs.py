"""Deterministic cost model. Rules: trip-world-rules skill. Never computed by an LLM."""
from datetime import timedelta

from pydantic import BaseModel

from trip_team.world import World, d

CATEGORIES = ("transport", "lodging", "activities", "documents", "local_transport")


class CostReport(BaseModel):
    total: float
    by_category: dict[str, float]
    per_traveler: dict[str, float]


def _nights(scn: dict) -> int:
    return (d(scn["trip"]["end_date"]) - d(scn["trip"]["start_date"])).days


def plan_cost(world: World, scn: dict, plan: dict) -> CostReport:
    cat = {c: 0.0 for c in CATEGORIES}
    known = {t["id"] for t in scn["travelers"]}
    ids = [i for i in (plan.get("traveler_ids") or [t["id"] for t in scn["travelers"]]) if i in known]
    per = {i: 0.0 for i in ids}
    dinfo = world.rules["destinations"].get(plan.get("destination"))
    if dinfo is None or plan.get("destination") not in scn["destinations_allowed"]:
        return CostReport(total=0.0, by_category=cat, per_traveler=per)

    for doc in plan.get("documents", []):
        rule = world.rules["documents"].get(doc.get("doc_id"))
        if not rule:
            continue
        for i in set(doc.get("traveler_ids", [])):
            if i in per:
                per[i] += rule["fee_pp_ils"]
                cat["documents"] += rule["fee_pp_ils"]

    for tr in plan.get("transport", []):
        t = world.transport.get(tr.get("transport_id"))
        if not t or t["city"] != plan["destination"]:
            continue
        for i in tr.get("traveler_ids", []):
            if i in per:
                per[i] += t["price_pp"]
                cat["transport"] += t["price_pp"]

    for lo in plan.get("lodging", []):
        h = world.hotels.get(lo.get("hotel_id"))
        if not h or h["city"] != plan["destination"]:
            continue
        try:
            n = (d(lo["check_out"]) - d(lo["check_in"])).days
        except Exception:
            continue
        if n <= 0:
            continue
        for room in lo.get("rooms", []):
            rate = h["room_price_per_night"].get(room.get("room_type"))
            if rate is None:
                continue
            occ = room.get("traveler_ids", [])
            price = rate * n
            cat["lodging"] += price
            for i in occ:
                if i in per:
                    per[i] += price / max(len(occ), 1)

    for day in plan.get("days", []):
        for it in day.get("items", []):
            a = world.acts.get(it.get("activity_id"))
            if not a or a["city"] != plan["destination"]:
                continue
            for i in it.get("traveler_ids", []):
                if i in per:
                    per[i] += a["price_pp"]
                    cat["activities"] += a["price_pp"]

    days = _nights(scn) + 1
    for i in ids:
        lt = dinfo["local_transport_pp_per_day"] * days
        per[i] += lt
        cat["local_transport"] += lt

    return CostReport(total=sum(cat.values()), by_category=cat, per_traveler=per)
