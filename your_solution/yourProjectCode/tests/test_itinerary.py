import json

import pytest

from trip_team import agents
from trip_team.agents import itinerary
from trip_team.checks import Violation
from trip_team.llm import AgentOutputError
from trip_team.schemas import Envelope, ItineraryProposal, LogisticsProposal
from trip_team.world import World, load_scenario

W = World.load()
S2 = load_scenario("s2")
ALL = ["noa", "dana", "itai", "ran", "yael"]
DATES = ["2027-03-11", "2027-03-12", "2027-03-13", "2027-03-14", "2027-03-15"]
LOGI = LogisticsProposal(
    transport=[{"transport_id": "T-ETH-B1", "date": "2027-03-11", "traveler_ids": ALL},
               {"transport_id": "T-ETH-B2", "date": "2027-03-15", "traveler_ids": ALL}],
    lodging=[{"hotel_id": "H-ETH-1", "check_in": "2027-03-11", "check_out": "2027-03-15",
              "rooms": [{"room_type": "double", "traveler_ids": ["noa", "dana"]}]}])
ENV = Envelope(group_remaining=1234, per_traveler_remaining={"ran": 777, "yael": 4321})


def plan(dates):
    return ItineraryProposal(days=[{"date": x, "items": []} for x in dates])


FULL = plan(DATES)
MISSING = plan([x for x in DATES if x != "2027-03-13"])


class Stub:
    def __init__(self, *answers):
        self.answers, self.users = list(answers), []

    def __call__(self, system, user, schema):
        self.users.append(user)
        return self.answers.pop(0)


def run(stub, feedback=(), previous=None):
    return itinerary.propose(W, S2, "ETH", ALL, LOGI, ENV, list(feedback), proposer=stub, previous=previous)


def section(user, name):
    body = user.split(f"## {name}\n", 1)[1]
    return body.split("\n\n## ", 1)[0]


def test_complete_answer_single_call():
    stub = Stub(FULL)
    assert run(stub) is FULL
    assert len(stub.users) == 1


def test_missing_date_reasks_once_with_that_date():
    stub = Stub(MISSING, FULL)
    assert run(stub) is FULL
    assert len(stub.users) == 2
    assert "missing day: 2027-03-13" in stub.users[1]
    assert "missing day: 2027-03-13" not in stub.users[0]
    assert "## gaps_to_fix" not in stub.users[0]


def test_always_missing_raises():
    with pytest.raises(AgentOutputError):
        run(Stub(MISSING, MISSING))


def test_user_text_slots_for_0313_exact():
    stub = Stub(FULL)
    run(stub)
    days = {x["date"]: x for x in json.loads(section(stub.users[0], "days"))}
    assert sorted(s["id"] for s in days["2027-03-13"]["slots"]) == ["A-ETH-01", "A-ETH-07", "A-ETH-10"]
    assert list(days) == DATES
    assert days["2027-03-11"]["window"][0] > "00:00"  # arrival day is narrowed by day_windows


def test_envelope_numbers_in_user_text():
    stub = Stub(FULL)
    run(stub)
    env = json.loads(section(stub.users[0], "envelope"))
    assert env == {"group_remaining": 1234, "per_traveler_remaining": {"ran": 777, "yael": 4321}}


def test_revision_shows_previous_and_feedback():
    stub = Stub(FULL)
    v = Violation(code="dietary", agent="itinerary", message_he="איתי באוכל לא צמחוני A-ETH-09",
                  traveler_id="itai", item_id="A-ETH-09")
    run(stub, [v], previous=MISSING)
    u = stub.users[0]
    assert json.loads(section(u, "previous_proposal")) == MISSING.model_dump()
    assert "איתי באוכל לא צמחוני A-ETH-09" in section(u, "feedback")


def test_no_previous_no_feedback_sections_on_first_call():
    stub = Stub(FULL)
    run(stub)
    assert "## previous_proposal" not in stub.users[0]
    assert "## feedback" not in stub.users[0]


def test_default_proposer_adapts_argument_order(monkeypatch):
    seen = {}

    def fake(schema, system, user, **kw):
        seen["args"] = (schema, system, user)
        return "ok"

    monkeypatch.setattr("trip_team.agents.structured", fake)
    assert agents.default_proposer("SYS", "USR", "SCHEMA") == "ok"
    assert seen["args"] == ("SCHEMA", "SYS", "USR")


def test_cli_itinerary_wires_inputs(tmp_path, monkeypatch):
    from trip_team import __main__ as cli
    seen = {}

    def fake(world, scn, dest, travelers, logistics, envelope, feedback, *, proposer=None, previous=None):
        seen.update(dest=dest, env=envelope, fb=feedback, prev=previous, logi=logistics)
        return FULL

    monkeypatch.setattr(itinerary, "propose", fake)
    inp, out = tmp_path / "i.json", tmp_path / "o.json"
    inp.write_text(json.dumps({"scenario_id": "s2", "destination": "ETH", "logistics": LOGI.model_dump()}),
                   encoding="utf-8")
    assert cli.main(["agent", "itinerary", "--input", str(inp), "--output", str(out)]) == 0
    assert seen["dest"] == "ETH" and seen["fb"] == [] and seen["prev"] is None
    assert seen["env"].group_remaining >= 0 and "ran" in seen["env"].per_traveler_remaining
    assert [d["date"] for d in json.loads(out.read_text(encoding="utf-8"))["days"]] == DATES
