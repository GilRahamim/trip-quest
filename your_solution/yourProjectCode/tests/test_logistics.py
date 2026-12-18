import pytest

from trip_team.agents import logistics
from trip_team.checks import Violation
from trip_team.llm import AgentOutputError
from trip_team.schemas import LogisticsProposal
from trip_team.world import World, load_scenario

W = World.load()
S2 = load_scenario("s2")
ALL = ["noa", "dana", "itai", "ran", "yael"]
OUT = {"transport_id": "T-ETH-F1", "date": "2027-03-11", "traveler_ids": ALL}
RET = {"transport_id": "T-ETH-R2", "date": "2027-03-15", "traveler_ids": ALL}
LODGE = [{"hotel_id": "H-ETH-2", "check_in": "2027-03-11", "check_out": "2027-03-15",
          "rooms": [{"room_type": "double", "traveler_ids": ["noa", "dana"]},
                    {"room_type": "double", "traveler_ids": ["itai", "ran"]},
                    {"room_type": "single", "traveler_ids": ["yael"]}]}]


def prop(transport):
    return LogisticsProposal(transport=transport, lodging=LODGE)


GOOD = prop([OUT, RET])
NO_RAN_RETURN = prop([OUT, dict(RET, traveler_ids=["noa", "dana", "itai", "yael"])])


class Stub:
    def __init__(self, *answers):
        self.answers, self.users = list(answers), []

    def __call__(self, system, user, schema):
        self.users.append(user)
        return self.answers.pop(0)


def run(stub, feedback=()):
    return logistics.propose(W, S2, "ETH", ALL, list(feedback), proposer=stub)


def test_complete_answer_single_call():
    stub = Stub(GOOD)
    assert run(stub) is GOOD
    assert len(stub.users) == 1


def test_missing_return_reasks_once_with_ran():
    stub = Stub(NO_RAN_RETURN, GOOD)
    assert run(stub) is GOOD
    assert len(stub.users) == 2
    assert "ran: 0 return transports" in stub.users[1]
    assert "ran: 0 return transports" not in stub.users[0]


def test_always_missing_raises():
    with pytest.raises(AgentOutputError):
        run(Stub(NO_RAN_RETURN, NO_RAN_RETURN))


def test_missing_night_detected():
    short = LogisticsProposal(transport=GOOD.transport, lodging=[dict(LODGE[0], check_out="2027-03-14")])
    stub = Stub(short, GOOD)
    run(stub)
    assert "on night 2027-03-14" in stub.users[1]
    assert "on night 2027-03-14" not in stub.users[0]


def test_feedback_in_user_text():
    fb = [Violation(code="steps", agent="logistics", message_he="דנה: 25 מדרגות במלון", traveler_id="dana"),
          Violation(code="budget", agent="either", message_he="חריגה בתקציב הקבוצתי")]
    stub = Stub(GOOD)
    run(stub, fb)
    for v in fb:
        assert v.message_he in stub.users[0]
    assert "H-ETH-2" in stub.users[0] or "T-ETH-F1" in stub.users[0]


def test_user_text_lists_candidates_only_from_dest():
    stub = Stub(GOOD)
    run(stub)
    assert "T-ETH-F1" in stub.users[0] and "T-ATH" not in stub.users[0]


def test_previous_proposal_in_user_text_only_when_given():
    prev = prop([dict(OUT, transport_id="T-ETH-B1"), dict(RET, transport_id="T-ETH-B2")])
    fb = [Violation(code="steps", agent="logistics", message_he="x", traveler_id="dana")]
    with_prev, without = Stub(GOOD), Stub(GOOD)
    logistics.propose(W, S2, "ETH", ALL, fb, proposer=with_prev, previous=prev)
    run(without, fb)
    assert "## previous_proposal" in with_prev.users[0] and "T-ETH-B2" in with_prev.users[0]
    assert "## previous_proposal" not in without.users[0]
