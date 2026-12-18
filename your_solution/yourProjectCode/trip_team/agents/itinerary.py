"""Itinerary agent: plans activities per day (LLM). It never writes budget, documents, transport or lodging."""
import json
from pathlib import Path

from trip_team import candidates
from trip_team.agents import default_proposer
from trip_team.checks import Violation
from trip_team.llm import AgentOutputError
from trip_team.schemas import Envelope, ItineraryProposal, LogisticsProposal, itinerary_schema
from trip_team.world import World, trip_dates

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "itinerary.md"


def _gaps(scn: dict, proposal) -> list[str]:
    """Post-condition: `days` covers every trip date (empty items allowed)."""
    p = proposal.model_dump() if hasattr(proposal, "model_dump") else proposal
    have = {day["date"] for day in p["days"]}
    return [f"missing day: {x.isoformat()}" for x in trip_dates(scn) if x.isoformat() not in have]


def _user_message(world: World, scn: dict, dest: str, travelers: list[str], logistics,
                  envelope: Envelope, feedback, previous) -> str:
    lg = logistics.model_dump() if hasattr(logistics, "model_dump") else logistics
    windows = candidates.day_windows(world, scn, dest, lg)
    people = [{"id": t["id"], "name": t["name"], "max_steps": t["max_steps"], "dietary": t["dietary"],
               "personal_budget_ils": t["personal_budget_ils"], "wishes": t["wishes"], "notes": t["notes"]}
              for t in scn["travelers"] if t["id"] in travelers]
    days = [{"date": x.isoformat(), "window": list(windows[x.isoformat()]),
             "slots": candidates.activity_slots(world, dest, x)} for x in trip_dates(scn)]
    sections = {
        "travelers": people,
        "trip": {"destination": dest, "dates": [x.isoformat() for x in trip_dates(scn)]},
        "days": days,
        "envelope": envelope.model_dump() if hasattr(envelope, "model_dump") else envelope,
    }
    parts = [f"## {k}\n{json.dumps(v, ensure_ascii=False)}" for k, v in sections.items()]
    if previous is not None:
        prev = previous.model_dump() if hasattr(previous, "model_dump") else previous
        parts.append(f"## previous_proposal\n{json.dumps(prev, ensure_ascii=False)}")
    if feedback:
        parts.append("## feedback\n" + "\n".join(f"- [{v.code}] {v.message_he}" for v in feedback))
    return "\n\n".join(parts)


def propose(world: World, scn: dict, dest: str, travelers: list[str], logistics: LogisticsProposal,
            envelope: Envelope, feedback: list[Violation], *, proposer=None,
            previous: ItineraryProposal | None = None) -> ItineraryProposal:
    """First proposal, or a revision when `feedback` holds the rules engine's violations."""
    proposer = proposer or default_proposer
    system = PROMPT.read_text(encoding="utf-8")
    schema = itinerary_schema(world, dest)
    user = _user_message(world, scn, dest, travelers, logistics, envelope, feedback, previous)
    result = proposer(system, user, schema)
    gaps = _gaps(scn, result)
    if not gaps:
        return result
    user = (_user_message(world, scn, dest, travelers, logistics, envelope, feedback, result)
            + "\n\n## gaps_to_fix\nYour proposal is incomplete:\n" + "\n".join(f"- {g}" for g in gaps))
    result = proposer(system, user, schema)
    gaps = _gaps(scn, result)
    if gaps:
        raise AgentOutputError("itinerary proposal still incomplete: " + "; ".join(gaps))
    return result
