import json
import time

import pytest

from trip_team.agents import travel_agent as ta
from trip_team.checks import Violation, check_plan
from trip_team.llm import AgentOutputError
from trip_team.schemas import (DestinationChoice, Fix, ItineraryProposal, LogisticsProposal,
                               Tradeoff, VetoNote)
from trip_team.trace import Trace
from trip_team.world import World, load_scenario

W = World.load()
S2 = load_scenario("s2")
ALL = ["noa", "dana", "itai", "ran", "yael"]
DATES = ["2027-03-11", "2027-03-12", "2027-03-13", "2027-03-14", "2027-03-15"]
WHO = ["itai", "ran", "yael"]

LOGI = LogisticsProposal(
    transport=[{"transport_id": "T-ETH-F1", "date": "2027-03-11", "traveler_ids": ALL},
               {"transport_id": "T-ETH-R2", "date": "2027-03-15", "traveler_ids": ALL}],
    lodging=[{"hotel_id": "H-ETH-2", "check_in": "2027-03-11", "check_out": "2027-03-15",
              "rooms": [{"room_type": "double", "traveler_ids": ["noa", "dana"]},
                        {"room_type": "double", "traveler_ids": ["itai", "ran"]}]},
             {"hotel_id": "H-ETH-3", "check_in": "2027-03-11", "check_out": "2027-03-15",
              "rooms": [{"room_type": "single", "traveler_ids": ["yael"]}]}])
# Dana (max 10 steps) in H-ETH-3 (24 steps): a hotel-steps violation owned by logistics.
LOGI_STEPS = LogisticsProposal(
    transport=LOGI.transport,
    lodging=[{"hotel_id": "H-ETH-2", "check_in": "2027-03-11", "check_out": "2027-03-15",
              "rooms": [{"room_type": "double", "traveler_ids": ["noa", "yael"]},
                        {"room_type": "double", "traveler_ids": ["itai", "ran"]}]},
             {"hotel_id": "H-ETH-3", "check_in": "2027-03-11", "check_out": "2027-03-15",
              "rooms": [{"room_type": "single", "traveler_ids": ["dana"]}]}])


def _item(aid, start, end, who):
    return {"activity_id": aid, "start": start, "end": end, "traveler_ids": list(who)}


def _days(extra_0312=()):
    return ItineraryProposal(days=[
        {"date": "2027-03-11", "items": [_item("A-ETH-06", "13:00", "14:30", ALL),
                                         _item("A-ETH-07", "20:30", "23:30", WHO)]},
        {"date": "2027-03-12", "items": [_item("A-ETH-01", "09:00", "12:00", ALL), *extra_0312]},
        {"date": "2027-03-13", "items": []},
        {"date": "2027-03-14", "items": [_item("A-ETH-04", "17:00", "19:00", ALL)]},
        {"date": "2027-03-15", "items": [_item("A-ETH-06", "12:00", "13:30", ALL)]},
    ])


GOOD = _days()
BAD = _days([_item("A-ETH-09", "13:00", "14:30", ["itai"])])  # dietary: itai is vegetarian
FIX_NOTE = VetoNote(route_to="itinerary", summary_he="וטו: איתי צמחוני ו-A-ETH-09 לא צמחונית",
                    fixes=[Fix(instruction_he="להחליף את A-ETH-09 ב-A-ETH-06 עבור איתי",
                               replace_id="A-ETH-09", with_id="A-ETH-06")])


class Proposer:
    """Stub proposer(system, user, schema): returns answers in order (last one repeats)."""

    def __init__(self, *answers):
        self.answers, self.users = list(answers), []

    def __call__(self, system, user, schema):
        self.users.append(user)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class NoteStub:
    def __init__(self, note=None, exc=None):
        self.note, self.exc, self.calls = note, exc, []

    def __call__(self, world, scn, dest, violations, proposal):
        self.calls.append([v.code for v in violations])
        if self.exc:
            raise self.exc
        return self.note


def choose_eth(world, scn, screens):
    return DestinationChoice(destination="ETH", reason_he="אילת היא היחידה שמותרת וזולה")


def no_tradeoffs(world, scn, wishes, decisions):
    return [Tradeoff(traveler_id="noa", issue="שקט", decision="H-ETH-2", reason="תקציב")]


def make_agents(itin, logi=None, note=None):
    return ta.Agents(choose=choose_eth,
                     logistics=ta.logistics_agent(logi or Proposer(LOGI)),
                     itinerary=ta.itinerary_agent(itin),
                     tradeoffs=no_tradeoffs,
                     veto_note=note or NoteStub(FIX_NOTE))


def run(agents):
    trace = Trace()
    res = ta.build(W, S2, set(), list(ALL), trace, agents)
    return res, trace.events


def seq(events):
    return [(e["agent"], e["action"], e["round"]) for e in events]


def section(user, name):
    return user.split(f"## {name}\n", 1)[1].split("\n\n## ", 1)[0]


OPENING = [("travel_agent", "propose", 1)] * 3 + [("logistics", "propose", 1),
                                                  ("travel_agent", "approve", 1),
                                                  ("itinerary", "propose", 1)]


def test_feasible_happy_path():
    res, ev = run(make_agents(Proposer(GOOD)))
    assert res.ok and res.destination == "ETH" and res.violations == []
    assert check_plan(W, S2, res.plan) == []
    assert seq(ev) == OPENING + [("travel_agent", "approve", 1)]
    assert ev[0]["action"] == "propose" and ev[-1]["action"] == "approve"
    assert len({e["agent"] for e in ev}) >= 2
    assert [e["step"] for e in ev] == list(range(1, len(ev) + 1))
    assert "ETH" in ev[2]["summary"] and "אילת היא היחידה" in ev[2]["summary"]


def test_assemble_budget_and_documents_from_code():
    res, _ = run(make_agents(Proposer(GOOD)))
    p = res.plan
    assert p["scenario_id"] == "s2" and p["status"] == "feasible" and p["traveler_ids"] == ALL
    # transport 280*2*5 = 2800, lodging 700*4*2 + 250*4 = 6600, local transport 0 in ETH
    acts = 140 * 5 + 90 * 3 + 45 * 5 + 120 * 5 + 140 * 5
    assert p["budget"] == {"total": 2800 + 6600 + acts,
                           "by_category": {"transport": 2800, "lodging": 6600, "activities": acts,
                                           "documents": 0, "local_transport": 0}}
    assert p["documents"] == []
    assert p["tradeoffs"] == [{"traveler_id": "noa", "issue": "שקט", "decision": "H-ETH-2",
                               "reason": "תקציב"}]


def test_assemble_documents_lon():
    plan = ta.assemble(W, S2, "LON", ALL, {"transport": [], "lodging": []}, {"days": []}, [])
    assert plan["documents"] == [{"doc_id": "DOC-UK-ETA", "traveler_ids": ALL}]
    assert plan["budget"]["by_category"]["documents"] == 75 * 5
    assert isinstance(plan["budget"]["total"], int)


def test_veto_then_fix():
    itin = Proposer(BAD, GOOD)
    note = NoteStub(FIX_NOTE)
    res, ev = run(make_agents(itin, note=note))
    assert res.ok and check_plan(W, S2, res.plan) == []
    assert seq(ev) == OPENING + [("travel_agent", "veto", 1), ("travel_agent", "revise", 2),
                                 ("itinerary", "revise", 2), ("travel_agent", "approve", 2)]
    assert ev[6]["summary"] == FIX_NOTE.summary_he
    assert "A-ETH-06" in ev[7]["summary"] and "itinerary" in ev[7]["summary"]
    assert note.calls == [["dietary"]]
    assert len(itin.users) == 2
    assert "## veto_note" not in itin.users[0] and "## feedback" not in itin.users[0]
    sent = json.loads(section(itin.users[1], "veto_note"))
    assert sent["fixes"] == [f.model_dump() for f in FIX_NOTE.fixes]
    assert "[dietary]" in section(itin.users[1], "feedback")
    assert json.loads(section(itin.users[1], "previous_proposal")) == BAD.model_dump()


def _steps_violation():
    from trip_team.rules_engine import review_logistics
    vs = review_logistics(W, S2, "ETH", LOGI_STEPS, set()).violations
    assert [(v.code, v.agent, v.traveler_id) for v in vs] == [("steps", "logistics", "dana")]
    return vs


def test_veto_note_guard_route_to_owner():
    vs = _steps_violation()
    note = VetoNote(route_to="itinerary", summary_he="דנה ב-H-ETH-3",
                    fixes=[Fix(instruction_he="להעביר את דנה ל-H-ETH-2", replace_id="H-ETH-3",
                               with_id="H-ETH-2")])
    out = ta.guard_veto_note(note, vs, LOGI_STEPS.model_dump(), W, "ETH")
    assert out.route_to == "logistics"
    assert out.fixes == note.fixes and out.summary_he == "דנה ב-H-ETH-3"


def test_veto_note_guard_drops_foreign_id():
    vs = [Violation(code="dietary", agent="itinerary", message_he="x", traveler_id="itai",
                    item_id="A-ETH-09")]
    keep = Fix(instruction_he="להחליף ב-A-ETH-06", replace_id="A-ETH-09", with_id="A-ETH-06")
    foreign = Fix(instruction_he="להחליף ב-A-ATH-01", replace_id="A-ETH-09", with_id="A-ATH-01")
    unknown = Fix(instruction_he="להחליף", replace_id="A-XXX-99", with_id="A-ETH-06")
    note = VetoNote(route_to="itinerary", summary_he="s", fixes=[foreign, keep, unknown])
    out = ta.guard_veto_note(note, vs, BAD.model_dump(), W, "ETH")
    assert out.fixes == [keep]


def test_veto_note_guard_either_forced_to_logistics_without_paid_activities():
    vs = [Violation(code="budget", agent="either", message_he="over")]
    note = VetoNote(route_to="itinerary", summary_he="s")
    free = {"days": [{"date": DATES[0], "items": []}]}
    assert ta.guard_veto_note(note, vs, free, W, "ETH").route_to == "logistics"
    assert ta.guard_veto_note(note, vs, BAD.model_dump(), W, "ETH").route_to == "itinerary"


def test_veto_note_guard_empty_note_falls_back():
    vs = [Violation(code="dietary", agent="itinerary", message_he="איתי A-ETH-09"),
          Violation(code="steps", agent="logistics", message_he="דנה H-ETH-3")]
    out = ta.guard_veto_note(VetoNote(route_to="logistics", summary_he="  "), vs, {}, W, "ETH")
    assert out == VetoNote(route_to="itinerary", summary_he="איתי A-ETH-09; דנה H-ETH-3", fixes=[])
    assert ta.guard_veto_note(None, vs, {}, W, "ETH") == out


def test_veto_note_agent_error_falls_back_and_run_continues():
    itin = Proposer(BAD, GOOD)
    note = NoteStub(exc=AgentOutputError("bad json"))
    res, ev = run(make_agents(itin, note=note))
    assert note.calls == [["dietary"]]
    assert res.ok
    veto = [e for e in ev if e["action"] == "veto"]
    assert len(veto) == 1 and veto[0]["summary"] == ta.fallback_note(
        [Violation(code="dietary", agent="itinerary", message_he=_dietary_msg())], {}).summary_he
    assert seq(ev)[-3:] == [("travel_agent", "revise", 2), ("itinerary", "revise", 2),
                            ("travel_agent", "approve", 2)]
    sent = json.loads(section(itin.users[1], "veto_note"))
    assert sent["fixes"] == [] and sent["route_to"] == "itinerary"


def _dietary_msg():
    from trip_team.rules_engine import review_plan
    plan = ta.assemble(W, S2, "ETH", ALL, LOGI, BAD, [])
    return review_plan(W, S2, plan, set()).violations[0].message_he


def test_logistics_veto_routes_to_logistics_then_itinerary_revises():
    logi = Proposer(LOGI_STEPS, LOGI)
    note = NoteStub(VetoNote(route_to="itinerary", summary_he="דנה לא יכולה ב-H-ETH-3",
                             fixes=[Fix(instruction_he="דנה ל-H-ETH-2", replace_id="H-ETH-3",
                                        with_id="H-ETH-2")]))
    itin = Proposer(GOOD)
    res, ev = run(make_agents(itin, logi=logi, note=note))
    assert res.ok
    assert seq(ev) == [("travel_agent", "propose", 1)] * 3 + [
        ("logistics", "propose", 1), ("travel_agent", "veto", 1), ("travel_agent", "revise", 2),
        ("logistics", "revise", 2), ("travel_agent", "approve", 2), ("itinerary", "propose", 2),
        ("travel_agent", "approve", 2)]
    assert "H-ETH-2" in json.loads(section(logi.users[1], "veto_note"))["fixes"][0]["with_id"]
    assert len(itin.users) == 1


def test_round_limit_terminates():
    calls = []
    inner = ta.itinerary_agent(Proposer(BAD))

    def counting(*a, **k):
        calls.append(k.get("note"))
        return inner(*a, **k)

    agents = make_agents(Proposer(BAD))
    agents.itinerary = counting
    t0 = time.perf_counter()
    res, ev = run(agents)
    assert time.perf_counter() - t0 < 2
    assert len(calls) == 3
    assert not res.ok and res.plan is None and res.destination == "ETH"
    assert [v.code for v in res.violations] == ["dietary"]
    assert max(e["round"] for e in ev) == 3
    assert seq(ev) == OPENING + [
        ("travel_agent", "veto", 1), ("travel_agent", "revise", 2), ("itinerary", "revise", 2),
        ("travel_agent", "veto", 2), ("travel_agent", "revise", 3), ("itinerary", "revise", 3),
        ("travel_agent", "veto", 3)]


def test_itinerary_agent_error_is_grounding_veto():
    itin = Proposer(ItineraryProposal(days=[]), ItineraryProposal(days=[]), GOOD)
    res, ev = run(make_agents(itin, note=NoteStub(exc=AgentOutputError("x"))))
    assert res.ok
    assert seq(ev) == OPENING[:-1] + [("travel_agent", "veto", 1), ("travel_agent", "revise", 2),
                                      ("itinerary", "propose", 2), ("travel_agent", "approve", 2)]
    from trip_team.agents.itinerary import _gaps
    err = "itinerary proposal still incomplete: " + "; ".join(_gaps(S2, ItineraryProposal(days=[])))
    assert ev[5]["summary"] == f"הצעת itinerary לא תקינה: {err}"


def test_choose_returning_none_falls_back_to_cheapest():
    agents = make_agents(Proposer(GOOD))
    agents.choose = lambda world, scn, screens: None
    res, ev = run(agents)
    assert res.ok and res.destination == "ETH"
    assert ev[2]["summary"].startswith("נבחר היעד ETH (הזול מבין המותרים")
    assert "לא התקבלה בחירה מה-LLM" in ev[2]["summary"]


def test_tradeoffs_fallback_skips_wish_without_traveler_name(monkeypatch):
    monkeypatch.setattr(ta, "soft_wishes", lambda world, scn, plan: [
        "איתי ביקש חיי לילה", "המלון לא שקט"])

    def broken(world, scn, wishes, decisions):
        raise AgentOutputError("bad")

    agents = make_agents(Proposer(GOOD))
    agents.tradeoffs = broken
    res, _ = run(agents)
    assert [(t["traveler_id"], t["issue"]) for t in res.plan["tradeoffs"]] == [
        ("itai", "איתי ביקש חיי לילה")]


def test_build_with_reordered_travelers_uses_full_scenario():
    seen = []

    def choose(world, scn, screens):
        seen.append(scn)
        return DestinationChoice(destination="ETH", reason_he="r")

    agents = make_agents(Proposer(GOOD))
    agents.choose = choose
    res = ta.build(W, S2, set(), list(reversed(ALL)), Trace(), agents)
    assert res.ok and seen[0] is S2


def test_choose_outside_allowed_is_overridden():
    agents = make_agents(Proposer(GOOD))
    agents.choose = lambda world, scn, screens: DestinationChoice(destination="ATH", reason_he="יוון")
    res, ev = run(agents)
    assert res.destination == "ETH"
    assert "ATH" in ev[2]["summary"] and "ETH" in ev[2]["summary"]


def test_choose_receives_only_allowed_screens():
    seen = []

    def choose(world, scn, screens):
        seen.extend(s.dest for s in screens)
        return DestinationChoice(destination="ETH", reason_he="r")

    agents = make_agents(Proposer(GOOD))
    agents.choose = choose
    run(agents)
    assert seen == ["ETH"]


def test_no_allowed_destination_stops_without_agents():
    s4 = load_scenario("s4")
    agents = make_agents(Proposer(GOOD))
    agents.choose = lambda *a: pytest.fail("choose must not be called")
    trace = Trace()
    res = ta.build(W, s4, set(), [t["id"] for t in s4["travelers"]], trace, agents)
    assert not res.ok and res.destination is None and res.plan is None
    assert {v.code for v in res.violations} >= {"passport"}
    assert seq(trace.events) == [("travel_agent", "propose", 1)] * 2


# --- pure routers ---

def test_router_after_review():
    v_it = Violation(code="dietary", agent="itinerary", message_he="m")
    v_ta = Violation(code="passport", agent="travel_agent", message_he="m")
    assert ta.after_review({"violations": [], "round": 3}) == "approve"
    assert ta.after_review({"violations": [v_it], "round": 1}) == "send_back"
    assert ta.after_review({"violations": [v_it], "round": 2}) == "send_back"
    assert ta.after_review({"violations": [v_it], "round": 3}) == "stop"
    assert ta.after_review({"violations": [v_ta], "round": 1}) == "stop"


def test_router_after_screen_and_send_back():
    assert ta.after_screen({"result": None}) == "choose_destination"
    assert ta.after_screen({"result": {"ok": False}}) == "stop"
    assert ta.after_send_back({"route": "logistics"}) == "logistics"
    assert ta.after_send_back({"route": "itinerary"}) == "itinerary"
    assert ta.after_choose({"result": None}) == "logistics"


# --- default LLM pieces, driven by stub proposers (no network) ---

def test_write_veto_prompt_and_input():
    seen = {}

    def proposer(system, user, schema):
        seen.update(system=system, user=user, schema=schema)
        return FIX_NOTE

    vs = [Violation(code="dietary", agent="itinerary", message_he="איתי A-ETH-09", traveler_id="itai",
                    item_id="A-ETH-09")]
    assert ta.write_veto(W, S2, "ETH", vs, BAD.model_dump(), proposer=proposer) is FIX_NOTE
    assert seen["schema"] is VetoNote
    assert seen["system"] == (ta.PROMPTS / "veto_note.md").read_text(encoding="utf-8")
    assert json.loads(section(seen["user"], "violations")) == [vs[0].model_dump()]
    cand = json.loads(section(seen["user"], "candidates"))
    assert "A-ETH-06" in cand["activities"] and "A-ATH-01" not in cand["activities"]
    assert cand["hotels"] == ["H-ETH-1", "H-ETH-2", "H-ETH-3"]


def test_choose_llm_schema_only_allows_screened():
    from pydantic import ValidationError
    from trip_team.rules_engine import screen_destinations
    allowed = [s for s in screen_destinations(W, S2, set()) if s.allowed]
    seen = {}

    def proposer(system, user, schema):
        seen["schema"] = schema
        return schema(destination="ETH", reason_he="r")

    assert ta.choose_destination_llm(W, S2, allowed, proposer=proposer).destination == "ETH"
    with pytest.raises(ValidationError):
        seen["schema"](destination="LON", reason_he="r")


def test_tradeoffs_llm_limits_traveler_ids():
    from pydantic import ValidationError
    seen = {}

    def proposer(system, user, schema):
        seen.update(schema=schema, user=user)
        return schema(tradeoffs=[{"traveler_id": "noa", "issue": "i", "decision": "d", "reason": "r"}])

    out = ta.write_tradeoffs(W, S2, ["נועה ביקשה שקט"], ["נועה: חדר double"], proposer=proposer)
    assert out == [Tradeoff(traveler_id="noa", issue="i", decision="d", reason="r")]
    assert json.loads(section(seen["user"], "soft_wishes")) == ["נועה ביקשה שקט"]
    with pytest.raises(ValidationError):
        seen["schema"](tradeoffs=[{"traveler_id": "bob", "issue": "i", "decision": "d", "reason": "r"}])


def test_default_agents_are_llm_versions_and_prompts_clean():
    a = ta.Agents()
    assert a.choose is ta.choose_destination_llm and a.veto_note is ta.write_veto
    assert a.tradeoffs is ta.write_tradeoffs and callable(a.logistics) and callable(a.itinerary)
    import re
    for name in ("travel_agent.md", "veto_note.md"):
        text = (ta.PROMPTS / name).read_text(encoding="utf-8").lower()
        assert not re.search(r"rules[ _]engine[ _]agent|rules engine is an agent", text)
        assert "sk-ant" not in text
