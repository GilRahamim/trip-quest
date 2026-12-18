import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from trip_team.rules_engine import envelope, review_logistics, review_plan, screen_destinations
from trip_team.schemas import LogisticsProposal, itinerary_schema, logistics_schema
from trip_team.trace import Trace
from trip_team.world import World, load_scenario

FIX = Path(__file__).parent / "fixtures"
W = World.load()
S2 = load_scenario("s2")
ALL = ["noa", "dana", "itai", "ran", "yael"]
TRANSPORT = [{"transport_id": "T-ETH-F1", "date": "2027-03-11", "traveler_ids": ALL},
             {"transport_id": "T-ETH-R2", "date": "2027-03-15", "traveler_ids": ALL}]


def lodging(rooms):
    return [{"hotel_id": h, "check_in": "2027-03-11", "check_out": "2027-03-15",
             "rooms": [{"room_type": t, "traveler_ids": ids}] } for h, t, ids in rooms]


def logi(rooms):
    return LogisticsProposal(transport=TRANSPORT, lodging=lodging(rooms))


GOOD = [("H-ETH-2", "double", ["noa", "dana"]), ("H-ETH-2", "double", ["itai", "ran"]),
        ("H-ETH-3", "single", ["yael"])]


def test_route_hotel_steps():
    bad = [("H-ETH-2", "double", ["noa", "itai"]), ("H-ETH-2", "double", ["ran", "yael"]),
           ("H-ETH-3", "single", ["dana"])]
    r = review_logistics(W, S2, "ETH", logi(bad), set())
    assert r.verdict == "veto"
    assert any(v.code == "steps" and v.agent == "logistics" and v.traveler_id == "dana"
               for v in r.violations)


def _s0_plan():
    return json.loads((FIX / "example_trip_plan.json").read_text(encoding="utf-8"))


def _s0():
    return json.loads((FIX / "example_scenario.json").read_text(encoding="utf-8"))


def test_review_approve():
    r = review_plan(W, _s0(), _s0_plan(), set())
    assert r.verdict == "approve" and r.violations == []


def test_route_vegetarian():
    plan = _s0_plan()
    plan["days"][1]["items"].append({"activity_id": "A-ETH-09", "start": "12:00", "end": "13:30",
                                     "traveler_ids": ["itai"]})
    r = review_plan(W, S2 if False else _s0(), plan, set())
    assert any(v.code == "dietary" and v.agent == "itinerary" for v in r.violations)


def test_route_budget_either():
    scn = copy.deepcopy(_s0())
    scn["group_budget_ils"] = 1000
    r = review_plan(W, scn, _s0_plan(), set())
    assert any(v.code == "budget" and v.agent == "either" for v in r.violations)


def test_envelope_s2():
    env = envelope(W, S2, "ETH", logi(GOOD), set())
    assert env.group_remaining == 17500 - 2800 - (700 * 4 * 2 + 250 * 4)
    assert env.per_traveler_remaining == {"ran": 3200 - 560 - 1400}


def test_schema_rejects_foreign_id():
    L = logistics_schema(W, "ETH")
    bad = {"transport": [], "notes_he": "", "lodging": [{"hotel_id": "H-ATH-1", "check_in": "x",
           "check_out": "y", "rooms": []}]}
    with pytest.raises(ValidationError):
        L.model_validate(bad)
    ok = {"transport": [], "lodging": [{"hotel_id": "H-ETH-1", "check_in": "x", "check_out": "y",
                                        "rooms": []}]}
    L.model_validate(ok)
    I = itinerary_schema(W, "ETH")
    with pytest.raises(ValidationError):
        I.model_validate({"days": [{"date": "d", "items": [{"activity_id": "A-ATH-01", "start": "1",
                                                            "end": "2", "traveler_ids": []}]}]})


def test_trace_round_bound():
    t = Trace()
    with pytest.raises(Exception):
        t.add("travel_agent", "propose", "x", round=4)
    t.add("travel_agent", "propose", "x", round=1)
    u = Trace()
    u.add("logistics", "revise", "y", round=2)
    t.extend(u)
    assert [e["step"] for e in t.events] == [1, 2]


def test_screen_destinations_passthrough():
    assert {s.dest for s in screen_destinations(W, S2, set())} == {"ETH", "ATH", "LON"}


def test_check_cli(tmp_path):
    from trip_team.__main__ import main
    inp, out = tmp_path / "i.json", tmp_path / "o.json"
    inp.write_text(json.dumps({"scenario_id": "s2", "destination": "ETH",
                               "logistics": logi(GOOD).model_dump()}), encoding="utf-8")
    assert main(["check", "--input", str(inp), "--output", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["verdict"] == "approve"
