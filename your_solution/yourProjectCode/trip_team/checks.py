"""Hard-rule checks (validator parity) and soft wishes. Deterministic, no LLM.

Routing field `agent` per the spec's veto-owner table:
transport, lodging, hotel steps -> logistics; activity, grounding, dietary, timing,
overlap, activity steps -> itinerary; budget/personal_budget -> either;
passport, abroad_only, documents, destination, everyone_travels -> travel_agent.
"""
from datetime import timedelta
from typing import Literal, Optional

from pydantic import BaseModel

from trip_team.costs import plan_cost
from trip_team.world import World, add_months, d, dow, hhmm, hours_for, tmin

Agent = Literal["logistics", "itinerary", "either", "travel_agent"]


class Violation(BaseModel):
    code: str
    agent: Agent
    message_he: str
    traveler_id: Optional[str] = None
    item_id: Optional[str] = None


def check_plan(world: World, scn: dict, plan: dict, relax: set = frozenset(),
               scope: Literal["logistics", "full"] = "full") -> list:
    out: list = []
    full = scope == "full"

    def v(code, agent, msg, traveler=None, item=None):
        out.append(Violation(code=code, agent=agent, message_he=msg, traveler_id=traveler, item_id=item))

    rules = world.rules
    start, end = d(scn["trip"]["start_date"]), d(scn["trip"]["end_date"])
    nights = (end - start).days
    tmap = {t["id"]: t for t in scn["travelers"]}
    all_ids = list(tmap)

    dest = plan.get("destination")
    if dest not in rules["destinations"] or dest not in scn["destinations_allowed"]:
        v("destination", "travel_agent", f'היעד "{dest}" לא קיים בחבילה או לא מותר בתרחיש')
        return out
    dinfo = rules["destinations"][dest]
    if scn.get("abroad_only") and not dinfo["abroad"] and "abroad_only" not in relax:
        v("abroad_only", "travel_agent", f'התרחיש דורש יעד בחו"ל, ו{dinfo["name"]} נמצאת בישראל')

    ids = plan.get("traveler_ids") or all_ids
    for i in ids:
        if i not in tmap:
            v("everyone_travels", "travel_agent", f'מטייל לא מוכר בתוכנית: "{i}"', i)
    ids = [i for i in ids if i in tmap]
    missing = [i for i in all_ids if i not in ids]
    if missing and "everyone_travels" not in relax:
        v("everyone_travels", "travel_agent",
          "לא כל המטיילים נמצאים בתוכנית: " + ", ".join(tmap[i]["name"] for i in missing), missing[0])

    # passport
    pr = dinfo.get("passport")
    if pr and "passport" not in relax:
        for i in ids:
            exp = d(tmap[i]["passport_expires"])
            name = tmap[i]["name"]
            if pr["type"] == "schengen":
                need = add_months(end, pr["min_validity_months_after_departure"])
                if exp < need:
                    v("passport", "travel_agent",
                      f'הדרכון של {name} תקף עד {exp}, ובאתונה צריך תוקף עד {need} לפחות (יציאה ב-{end})', i)
            elif pr["type"] == "valid_through_stay" and exp < end:
                v("passport", "travel_agent", f"הדרכון של {name} פג ב-{exp}, לפני סוף הטיול ({end})", i)

    # documents
    have: dict = {}
    for doc in plan.get("documents", []):
        if doc.get("doc_id") not in rules["documents"]:
            v("documents", "travel_agent", f'מסמך לא קיים בחבילה: "{doc.get("doc_id")}"', item=doc.get("doc_id"))
            continue
        have.setdefault(doc["doc_id"], set()).update(doc.get("traveler_ids", []))
    for need in dinfo["documents"]:
        for i in ids:
            if i not in have.get(need, set()):
                v("documents", "travel_agent",
                  f'חסר {rules["documents"][need]["name"]} עבור {tmap[i]["name"]}', i, need)

    # transport
    arrive, depart, seen = {}, {}, {}
    for tr in plan.get("transport", []):
        tid = tr.get("transport_id")
        t = world.transport.get(tid)
        if not t:
            v("transport", "logistics", f'מזהה תחבורה לא קיים בחבילה: "{tid}"', item=tid)
            continue
        if t["city"] != dest:
            v("transport", "logistics", f"{tid} שייך ליעד אחר", item=tid)
            continue
        try:
            date = d(tr["date"])
        except Exception:
            v("transport", "logistics", f"תאריך לא תקין ב-{tid}", item=tid)
            continue
        if dow(date) not in t["days"]:
            v("transport", "logistics", f'{tid} לא פועל ביום {rules["days"][dow(date)]} ({date})', item=tid)
        want = start if t["direction"] == "outbound" else end
        if date != want:
            v("transport", "logistics", f"{tid} צריך להיות ב-{want} ולא ב-{date}", item=tid)
        for i in tr.get("traveler_ids", []):
            if i not in ids:
                continue
            seen.setdefault((i, t["direction"]), []).append(tid)
            if t["direction"] == "outbound":
                arrive[i] = tmin(t["arrive"]) + dinfo["transfer_min"]
            else:
                buf = (rules["timing"]["flight_checkin_buffer_min"] if t["mode"] == "flight"
                       else rules["timing"]["bus_buffer_min"])
                depart[i] = tmin(t["depart"]) - buf - dinfo["transfer_min"]
    for i in ids:
        for dr, lab in (("outbound", "הלוך"), ("return", "חזור")):
            n = len(seen.get((i, dr), []))
            if n != 1:
                v("transport", "logistics", f'ל{tmap[i]["name"]} יש {n} כרטיסי {lab} (צריך בדיוק אחד)', i)

    # lodging
    bed: dict = {}
    for lo in plan.get("lodging", []):
        hid = lo.get("hotel_id")
        h = world.hotels.get(hid)
        if not h:
            v("lodging", "logistics", f'מלון לא קיים בחבילה: "{hid}"', item=hid)
            continue
        if h["city"] != dest:
            v("lodging", "logistics", f"{hid} נמצא ביעד אחר", item=hid)
            continue
        try:
            ci, co = d(lo["check_in"]), d(lo["check_out"])
        except Exception:
            v("lodging", "logistics", f"תאריכים לא תקינים ב-{hid}", item=hid)
            continue
        n = (co - ci).days
        if n <= 0:
            v("lodging", "logistics", f"check_out חייב להיות אחרי check_in ב-{hid}", item=hid)
            continue
        for room in lo.get("rooms", []):
            rt = room.get("room_type")
            if rt not in h["room_price_per_night"]:
                v("lodging", "logistics", f'סוג חדר לא קיים ב-{hid}: "{rt}"', item=hid)
                continue
            occ = room.get("traveler_ids", [])
            if len(occ) > rules["room_types"][rt]:
                v("lodging", "logistics",
                  f'בחדר {rt} ב-{hid} יש {len(occ)} אנשים, מותר {rules["room_types"][rt]}', item=hid)
            for i in occ:
                if i not in ids:
                    continue
                ms = tmap[i]["max_steps"]
                if ms is not None and h["steps"] > ms:
                    v("steps", "logistics",
                      f'{tmap[i]["name"]} לא יכול/ה לעלות {h["steps"]} מדרגות ב-{hid} (מקסימום {ms})', i, hid)
                for k in range(n):
                    bed.setdefault((i, ci + timedelta(days=k)), []).append(hid)
    for i in ids:
        for k in range(nights):
            day = start + timedelta(days=k)
            c = len(bed.get((i, day), []))
            if c != 1:
                v("lodging", "logistics", f'ל{tmap[i]["name"]} יש {c} מיטות בלילה של {day} (צריך בדיוק אחת)', i)

    # days / activities
    if full:
        busy: dict = {}
        for day in plan.get("days", []):
            try:
                date = d(day["date"])
            except Exception:
                v("activity", "itinerary", "תאריך לא תקין ביום בתוכנית")
                continue
            if not (start <= date <= end):
                v("activity", "itinerary", f"היום {date} מחוץ לטיול")
            for it in day.get("items", []):
                aid = it.get("activity_id")
                a = world.acts.get(aid)
                if not a:
                    v("grounding", "itinerary", f'פעילות לא קיימת בחבילה: "{aid}"', item=aid)
                    continue
                if a["city"] != dest:
                    v("activity", "itinerary", f'{aid} ({a["name"]}) נמצאת ביעד אחר', item=aid)
                    continue
                dname = rules["days"][dow(date)]
                if dow(date) not in a["days"]:
                    v("activity", "itinerary", f'{aid} ({a["name"]}) סגורה ביום {dname} ({date})', item=aid)
                    continue
                o, c = hours_for(a, dow(date))
                try:
                    s, e = tmin(it["start"]), tmin(it["end"])
                except Exception:
                    v("activity", "itinerary", f"שעות לא תקינות ב-{aid}", item=aid)
                    continue
                if s < tmin(o) or e > tmin(c):
                    v("activity", "itinerary",
                      f'{aid} ({a["name"]}) פתוחה {o}-{c} ביום {dname}, והתוכנית {it["start"]}-{it["end"]}', item=aid)
                if e - s < a["duration_min"]:
                    v("activity", "itinerary",
                      f'{aid} ({a["name"]}) דורשת לפחות {a["duration_min"]} דקות', item=aid)
                for i in it.get("traveler_ids", []):
                    if i not in ids:
                        v("activity", "itinerary", f'מטייל לא מוכר ב-{aid}: "{i}"', i, aid)
                        continue
                    t = tmap[i]
                    if t["max_steps"] is not None and a["steps"] > t["max_steps"]:
                        v("steps", "itinerary",
                          f'{t["name"]} לא יכול/ה לעלות {a["steps"]} מדרגות ב-{aid} ({a["name"]}), מקסימום {t["max_steps"]}',
                          i, aid)
                    if t["dietary"] == "vegetarian" and a["category"] == "food" and not a["vegetarian_ok"]:
                        v("dietary", "itinerary", f'{t["name"]} צמחוני/ת ו-{aid} ({a["name"]}) לא מתאימה', i, aid)
                    if date == start and i in arrive and s < arrive[i]:
                        v("timing", "itinerary",
                          f'{t["name"]} מגיע/ה רק בשעה {hhmm(arrive[i])} (כולל העברה), ו-{aid} מתחילה ב-{it["start"]}',
                          i, aid)
                    if date == end and i in depart and e > depart[i]:
                        v("timing", "itinerary",
                          f'{t["name"]} צריך/ה לצאת בשעה {hhmm(depart[i])} לכל המאוחר, ו-{aid} נגמרת ב-{it["end"]}',
                          i, aid)
                    for (bs, be, bid) in busy.get((i, date), []):
                        if s < be and bs < e:
                            v("overlap", "itinerary",
                              f'{t["name"]} בשתי פעילויות באותו זמן ({bid}, {aid}) ב-{date}', i, aid)
                    busy.setdefault((i, date), []).append((s, e, aid))

    # budget
    cost = plan_cost(world, scn, plan)
    if full:
        b = plan.get("budget", {})
        if abs(b.get("total", -1) - cost.total) > 1:
            v("budget", "either",
              f'הסכום ב-budget.total ({b.get("total")}) שונה מהחישוב לפי החבילה ({round(cost.total)})')
    if "budget" not in relax:
        if cost.total > scn["group_budget_ils"]:
            v("budget", "either", f'העלות {round(cost.total)} חורגת מהתקציב הקבוצתי {scn["group_budget_ils"]}')
        for i in ids:
            cap = tmap[i]["personal_budget_ils"]
            if cap is not None and cost.per_traveler.get(i, 0) > cap:
                v("personal_budget", "either",
                  f'העלות האישית של {tmap[i]["name"]} ({round(cost.per_traveler[i])}) חורגת מהתקרה שלו/ה ({cap})', i)
    return out


def soft_wishes(world: World, scn: dict, plan: dict) -> list:
    names = {t["id"]: t["name"] for t in scn["travelers"]}
    nature = {i: 0 for i in names}
    night = {i: 0 for i in names}
    for day in plan.get("days", []):
        for it in day.get("items", []):
            a = world.acts.get(it.get("activity_id"))
            if not a:
                continue
            for i in it.get("traveler_ids", []):
                if i in names:
                    nature[i] += a["category"] == "nature"
                    night[i] += a["category"] == "nightlife"
    w = []
    if "noa" in names and nature["noa"] == 0:
        w.append(f'{names["noa"]} ביקשה טבע ואין לה פעילות טבע. אם זה מכוון, כתבו את זה ב-tradeoffs')
    if "itai" in names and night["itai"] == 0:
        w.append(f'{names["itai"]} ביקש חיי לילה ואין לו פעילות כזאת. אם זה מכוון, כתבו את זה ב-tradeoffs')
    for lo in plan.get("lodging", []):
        h = world.hotels.get(lo.get("hotel_id"))
        for room in lo.get("rooms", []):
            if h and "noa" in room.get("traveler_ids", []) and not h["quiet"]:
                w.append(f'{names.get("noa", "נועה")} ביקשה שקט, ו-{h["id"]} ({h["name"]}) לא שקט. '
                         "אם זה מכוון, כתבו את זה ב-tradeoffs")
    return w
