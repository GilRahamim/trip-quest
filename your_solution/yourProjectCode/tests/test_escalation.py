import json

import pytest

from trip_team.agents import travel_agent as ta
from trip_team.checks import Violation, check_plan
from trip_team.schemas import DestinationChoice, ItineraryProposal, LogisticsProposal
from trip_team.stage1 import evaluate_plan
from trip_team.world import World, dow, load_scenario, trip_dates

W = World.load()
S2 = load_scenario("s2")
S4 = load_scenario("s4")


# --- stubs that build a valid plan for whatever destination and travelers they are given ---

def _cheapest(dest, direction, date):
    opts = [t for t in W.transport.values() if t["city"] == dest and t["direction"] == direction
            and dow(date) in t["days"]]
    return min(opts, key=lambda t: t["price_pp"])["id"]


def stub_logistics(world, scn, dest, travelers, feedback, *, previous=None, note=None):
    dates = trip_dates(scn)
    people = [t for t in scn["travelers"] if t["id"] in travelers]
    max_steps = min([t["max_steps"] for t in people if t["max_steps"] is not None] or [10**6])
    hotels = [h for h in W.hotels.values() if h["city"] == dest and h["steps"] <= max_steps
              and "double" in h["room_price_per_night"]]
    hotel = min(hotels, key=lambda h: h["room_price_per_night"]["double"])
    ids = [t["id"] for t in people]
    rooms = [{"room_type": "double", "traveler_ids": ids[i:i + 2]} for i in range(0, len(ids), 2)]
    return LogisticsProposal(
        transport=[{"transport_id": _cheapest(dest, "outbound", dates[0]), "date": dates[0].isoformat(),
                    "traveler_ids": ids},
                   {"transport_id": _cheapest(dest, "return", dates[-1]), "date": dates[-1].isoformat(),
                    "traveler_ids": ids}],
        lodging=[{"hotel_id": hotel["id"], "check_in": dates[0].isoformat(),
                  "check_out": dates[-1].isoformat(), "rooms": rooms}])


def stub_itinerary(world, scn, dest, travelers, logistics, envelope, feedback, *, previous=None, note=None):
    return ItineraryProposal(days=[{"date": x.isoformat(), "items": []} for x in trip_dates(scn)])


def choose_first(world, scn, screens):
    return DestinationChoice(destination=screens[0].dest, reason_he="הזול ביותר")


class QuestionStub:
    def __init__(self):
        self.calls = []

    def __call__(self, world, scn, violated, alternatives):
        self.calls.append((list(violated), [a["relaxes"] for a in alternatives]))
        return "נועה, איזו חלופה לבחור?"


def stub_agents(**over):
    a = ta.Agents(choose=choose_first, logistics=stub_logistics, itinerary=stub_itinerary,
                  tradeoffs=lambda world, scn, wishes, decisions: [],
                  veto_note=lambda *a, **k: None, question=QuestionStub())
    for k, v in over.items():
        setattr(a, k, v)
    return a


def test_s4_alternatives():
    agents = stub_agents()
    plan, events = ta.run_scenario("s4", agents)
    assert plan["status"] == "infeasible" and plan["scenario_id"] == "s4"
    assert len(plan["alternatives"]) >= 2
    for alt in plan["alternatives"]:
        assert isinstance(alt["relaxes"], list) and alt["relaxes"]
        assert alt["status"] == "feasible" and alt["destination"] in ("ETH", "ATH", "LON")
        assert check_plan(W, S4, alt, set(alt["relaxes"])) == []
    assert plan["question_for_human"].strip()
    assert plan["violated_constraints"] and all(isinstance(v, str) for v in plan["violated_constraints"])
    assert evaluate_plan(W, S4, plan) == []
    actions = [e["action"] for e in events]
    assert "escalate" in actions
    assert all(1 <= e["round"] <= 3 for e in events)
    assert [e["step"] for e in events] == list(range(1, len(events) + 1))
    assert len({e["agent"] for e in events}) >= 2


def test_s4_alternatives_follow_d8_order_and_trace():
    agents = stub_agents()
    plan, events = ta.run_scenario("s4", agents)
    relaxes = [a["relaxes"] for a in plan["alternatives"]]
    assert relaxes == [["budget"], ["passport"], ["abroad_only"]]
    assert [a["destination"] for a in plan["alternatives"]] == ["LON", "ATH", "ETH"]
    # the escalate comes right after the failed main screening, before any alternative build
    assert [(e["agent"], e["action"]) for e in events[:3]] == [
        ("travel_agent", "propose"), ("travel_agent", "propose"), ("travel_agent", "escalate")]
    tries = [e["summary"] for e in events if e["summary"].startswith("מנסה חלופה שמשחררת")]
    assert [t.split(" ")[3].rstrip(":") for t in tries] == ["budget", "passport", "abroad_only"]
    alt_events = [e for e in events if e["summary"].startswith("חלופה: משחררת")]
    assert len(alt_events) == len(plan["alternatives"])
    assert all(e["agent"] == "travel_agent" and e["action"] == "propose" for e in alt_events)
    assert events[-1]["action"] == "escalate" and "נועה, איזו חלופה לבחור?" in events[-1]["summary"]
    assert agents.question.calls[0][1] == relaxes


def test_everyone_travels_alternative_drops_blocking_traveler():
    # only everyone_travels can open something when budget/passport/abroad_only are never tried
    agents = stub_agents()
    alt = ta._build_alternative(W, S4, ("everyone_travels",), [], agents, ta.Trace())
    assert alt is not None
    assert alt["relaxes"] == ["everyone_travels"] and "yael" not in alt["traveler_ids"]
    assert check_plan(W, S4, alt, {"everyone_travels"}) == []


def test_relax_key_that_changes_nothing_is_skipped():
    # s2: ETH is allowed already; abroad_only is not part of s2, so it never opens anything
    screens = ta.rules_engine.screen_destinations(W, S2, set())
    assert ta._relax_opens(W, S2, ("abroad_only",), [], screens) is False
    assert ta._relax_opens(W, S4, ("abroad_only",), [], ta.rules_engine.screen_destinations(W, S4, set()))


def test_fewer_than_two_alternatives_raises():
    def broken_logistics(world, scn, dest, travelers, feedback, *, previous=None, note=None):
        return LogisticsProposal(transport=[], lodging=[])

    agents = stub_agents(logistics=broken_logistics)
    with pytest.raises(ta.EscalationError):
        ta.run_scenario("s4", agents)


def test_full_scenario_recheck_drops_alternatives(monkeypatch):
    # builds pass the rules engine, but the re-check on the full scenario fails: never written
    monkeypatch.setattr(ta, "check_plan", lambda *a, **k: [
        Violation(code="everyone_travels", agent="travel_agent", message_he="x")])
    with pytest.raises(ta.EscalationError):
        ta.run_scenario("s4", stub_agents())


def test_feasible_scenario_has_no_escalate():
    plan, events = ta.run_scenario("s2", stub_agents())
    assert plan["status"] == "feasible" and plan["destination"] == "ETH"
    assert "escalate" not in [e["action"] for e in events]
    assert check_plan(W, S2, plan) == []


def test_question_fallback_when_llm_fails():
    from trip_team.llm import AgentOutputError

    def broken(*a, **k):
        raise AgentOutputError("bad")

    plan, _ = ta.run_scenario("s4", stub_agents(question=broken))
    q = plan["question_for_human"]
    assert q.strip().endswith("?") and "budget" in q and "LON" in q


def test_write_question_prompt_and_schema():
    from trip_team.schemas import HumanQuestion
    seen = {}

    def proposer(system, user, schema):
        seen.update(system=system, user=user, schema=schema)
        return HumanQuestion(question_he="נועה, חלופה 1 או 2?")

    alts = [{"relaxes": ["budget"], "destination": "LON", "traveler_ids": ["noa"],
             "budget": {"total": 21000}}]
    q = ta.write_question(W, S4, ["תקציב"], alts, proposer=proposer)
    assert q == "נועה, חלופה 1 או 2?" and seen["schema"] is HumanQuestion
    assert "## task\nquestion_for_human" in seen["user"]
    assert "LON" in seen["user"] and "budget" in seen["user"]


# --- CLI ---

def test_cli_run_writes_utf8_files(tmp_path, monkeypatch):
    from trip_team import __main__ as cli
    from trip_team import paths
    monkeypatch.setattr(paths, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(ta, "run_scenario", lambda sid, agents=None: (
        {"scenario_id": sid, "status": "feasible", "tradeoffs": [{"issue": "נועה"}]},
        [{"step": 1, "agent": "travel_agent", "action": "propose", "summary": "שלום", "round": 1}]))
    assert cli.main(["run", "s1", "s2"]) == 0
    for sid in ("s1", "s2"):
        p = tmp_path / f"trip_plan_{sid}.json"
        t = tmp_path / f"trace_{sid}.json"
        raw = p.read_text(encoding="utf-8")
        assert "נועה" in raw and "\\u" not in raw and raw.startswith('{\n  "scenario_id"')
        assert json.loads(raw)["scenario_id"] == sid
        assert json.loads(t.read_text(encoding="utf-8"))[0]["summary"] == "שלום"
        assert "שלום" in t.read_text(encoding="utf-8")


def test_cli_run_all_and_escalation_error_writes_nothing(tmp_path, monkeypatch):
    from trip_team import __main__ as cli
    from trip_team import paths
    monkeypatch.setattr(paths, "OUTPUTS_DIR", tmp_path)
    done = []

    def fake(sid, agents=None):
        if sid == "s4":
            raise ta.EscalationError("only 1 alternative")
        done.append(sid)
        return {"scenario_id": sid, "status": "feasible"}, [{"step": 1}]

    monkeypatch.setattr(ta, "run_scenario", fake)
    assert cli.main(["run", "--all"]) == 1
    assert done == ["s1", "s2", "s3"]
    assert not (tmp_path / "trip_plan_s4.json").exists() and not (tmp_path / "trace_s4.json").exists()
    assert (tmp_path / "trip_plan_s3.json").exists()
