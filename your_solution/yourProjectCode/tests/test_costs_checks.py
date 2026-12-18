import copy
import importlib.util
import json
from pathlib import Path

from trip_team.checks import check_plan, soft_wishes
from trip_team.costs import plan_cost
from trip_team.paths import VALIDATOR
from trip_team.world import World, load_scenario

FIX = Path(__file__).parent / "fixtures"
W = World.load()
SCN = json.loads((FIX / "example_scenario.json").read_text(encoding="utf-8"))
PLAN = json.loads((FIX / "example_trip_plan.json").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("validate_mod", VALIDATOR)
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)
VW = V.World(str(VALIDATOR.parent.parent / "data"))

# validator prefix -> our code(s)
PREFIX_MAP = {"traveler": "everyone_travels", "days": "activity", "personal_budget": "budget"}


def plan_copy():
    return copy.deepcopy(PLAN)


def item(plan, act_id):
    for day in plan["days"]:
        for it in day["items"]:
            if it["activity_id"] == act_id:
                return day, it
    raise KeyError(act_id)


def validator_categories(plan):
    fails, _ = V.check_trip_plan(VW, SCN, copy.deepcopy(plan))
    return {f.split(":")[0] for f in fails}


def our_categories(plan):
    return {PREFIX_MAP.get(v.code, v.code) for v in check_plan(W, SCN, plan)}


def test_example_plan_clean():
    assert check_plan(W, SCN, PLAN) == []
    r = plan_cost(W, SCN, PLAN)
    assert round(r.total) == 17475
    assert r.by_category == {
        "transport": 2000, "lodging": 8400, "activities": 7075, "documents": 0, "local_transport": 0,
    }


def mutations():
    out = {}
    p = plan_copy()
    for lo in p["lodging"]:
        for room in lo["rooms"]:
            if "dana" in room["traveler_ids"]:
                lo["hotel_id"] = "H-ETH-3"
    out["dana_hotel_steps"] = p

    p = plan_copy()
    p["days"][0]["items"].append(
        {"activity_id": "A-ETH-09", "start": "12:00", "end": "13:30", "traveler_ids": ["itai"]})
    out["itai_meat"] = p

    p = plan_copy()
    p["days"][0]["items"].append(
        {"activity_id": "A-ETH-03", "start": "10:00", "end": "12:00", "traveler_ids": ["dana"]})
    out["dana_stairs"] = p

    p = plan_copy()
    _, it = item(p, "A-ETH-02")
    it["start"] = "09:00"
    it["end"] = "13:00"
    out["short_jeep"] = p

    p = plan_copy()
    for tr in p["transport"]:
        if tr["transport_id"] == "T-ETH-R2":
            tr["traveler_ids"].remove("ran")
    out["ran_no_return"] = p

    p = plan_copy()
    p["budget"]["total"] += 5
    out["total_off"] = p
    return out


def test_parity_with_validator():
    assert our_categories(PLAN) == validator_categories(PLAN) == set()
    for name, p in mutations().items():
        v_cats, o_cats = validator_categories(p), our_categories(p)
        assert v_cats, name
        assert v_cats == o_cats, (name, v_cats, o_cats)
        vp = copy.deepcopy(p)
        V.check_trip_plan(VW, SCN, vp)
        assert round(plan_cost(W, SCN, p).total) == vp["_computed"]["total"], name


def test_mutation_categories_specific():
    m = mutations()
    assert "steps" in our_categories(m["dana_hotel_steps"])
    assert "dietary" in our_categories(m["itai_meat"])
    assert "steps" in our_categories(m["dana_stairs"])
    assert "activity" in our_categories(m["short_jeep"])
    assert "transport" in our_categories(m["ran_no_return"])
    assert "budget" in our_categories(m["total_off"])


def over_budget_scn():
    s = copy.deepcopy(SCN)
    s["group_budget_ils"] = 10000
    return s


def test_budget_owner_either():
    vs = [v for v in check_plan(W, over_budget_scn(), PLAN) if v.code == "budget"]
    assert len(vs) == 1
    assert vs[0].agent == "either"


def test_check_friday_override():
    scn = load_scenario("s2")
    plan = {
        "scenario_id": "s2", "status": "feasible", "destination": "ETH",
        "days": [{"date": "2027-03-12", "items": [
            {"activity_id": "A-ETH-05", "start": "18:00", "end": "19:30", "traveler_ids": ["noa"]}]}],
    }
    vs = [v for v in check_plan(W, scn, plan) if v.code == "activity"]
    assert len(vs) == 1
    assert vs[0].agent == "itinerary"
    assert vs[0].item_id == "A-ETH-05"


def test_relax_budget():
    scn = over_budget_scn()
    scn["travelers"][3]["personal_budget_ils"] = 100
    assert any(v.code in ("budget", "personal_budget") for v in check_plan(W, scn, PLAN))
    vs = check_plan(W, scn, PLAN, relax={"budget"})
    assert not [v for v in vs if v.code in ("budget", "personal_budget")]


def test_logistics_scope_skips_days():
    p = plan_copy()
    p["days"] = []
    assert check_plan(W, SCN, p, scope="logistics") == []


def test_soft_wishes():
    p = plan_copy()
    for day in p["days"]:
        day["items"] = [i for i in day["items"] if W.acts[i["activity_id"]]["category"] != "nightlife"]
    ws = soft_wishes(W, SCN, p)
    assert any("איתי" in w for w in ws)
    assert soft_wishes(W, SCN, PLAN) == []
