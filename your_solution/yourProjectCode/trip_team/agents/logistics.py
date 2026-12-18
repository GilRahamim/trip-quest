"""Logistics agent: picks transport and lodging (LLM). It never sees or writes prices or budgets."""
import json
from pathlib import Path

from trip_team import candidates
from trip_team.checks import Violation
from trip_team.llm import AgentOutputError, structured
from trip_team.schemas import LogisticsProposal, logistics_schema
from trip_team.world import World, d, trip_dates

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "logistics.md"


def _gaps(world: World, scn: dict, travelers: list[str], proposal) -> list[str]:
    """Post-condition: 1 outbound + 1 return per traveler, a room for every night."""
    p = proposal.model_dump() if hasattr(proposal, "model_dump") else proposal
    gaps = []
    for direction in ("outbound", "return"):
        count = {t: 0 for t in travelers}
        for tr in p["transport"]:
            t = world.transport.get(tr["transport_id"])
            if t and t["direction"] == direction:
                for i in tr["traveler_ids"]:
                    if i in count:
                        count[i] += 1
        for i, n in count.items():
            if n != 1:
                gaps.append(f"{i}: {n} {direction} transports (need exactly 1)")
    nights = [x.isoformat() for x in trip_dates(scn)[:-1]]
    for night in nights:
        beds = {t: 0 for t in travelers}
        for lo in p["lodging"]:
            if lo["check_in"] <= night < lo["check_out"]:
                for room in lo["rooms"]:
                    for i in room["traveler_ids"]:
                        if i in beds:
                            beds[i] += 1
        for i, n in beds.items():
            if n != 1:
                gaps.append(f"{i}: {n} rooms on night {night} (need exactly 1)")
    return gaps


def _user_message(world: World, scn: dict, dest: str, travelers: list[str], feedback, previous) -> str:
    dates = trip_dates(scn)
    start, end = dates[0].isoformat(), dates[-1].isoformat()
    people = [{"id": t["id"], "name": t["name"], "max_steps": t["max_steps"], "dietary": t["dietary"],
               "personal_budget_ils": t["personal_budget_ils"], "wishes": t["wishes"], "notes": t["notes"]}
              for t in scn["travelers"] if t["id"] in travelers]
    cand = {"outbound": candidates.transport_options(world, dest, start, "outbound"),
            "return": candidates.transport_options(world, dest, end, "return"),
            "hotels": candidates.hotel_options(world, dest)}
    sections = {
        "travelers": people,
        "trip": {"destination": dest, "outbound_date": start, "return_date": end,
                 "nights": [x.isoformat() for x in dates[:-1]]},
        "candidates": cand,
        "cost_rules": world.rules["costs"],
        "budget": {"group_budget_ils": scn["group_budget_ils"],
                   "personal_caps": {p["id"]: p["personal_budget_ils"] for p in people
                                     if p["personal_budget_ils"] is not None}},
    }
    parts = [f"## {k}\n{json.dumps(v, ensure_ascii=False)}" for k, v in sections.items()]
    if previous is not None:
        prev = previous.model_dump() if hasattr(previous, "model_dump") else previous
        parts.append(f"## previous_proposal\n{json.dumps(prev, ensure_ascii=False)}")
    if feedback:
        parts.append("## feedback\n" + "\n".join(f"- [{v.code}] {v.message_he}" for v in feedback))
    return "\n\n".join(parts)


def propose(world: World, scn: dict, dest: str, travelers: list[str], feedback: list[Violation],
            *, proposer=None, previous: LogisticsProposal | None = None) -> LogisticsProposal:
    """First proposal, or a revision when `feedback` holds the rules engine's violations."""
    proposer = proposer or (lambda system, user, schema: structured(schema, system, user))
    system = PROMPT.read_text(encoding="utf-8")
    schema = logistics_schema(world, dest)
    user = _user_message(world, scn, dest, travelers, feedback, previous)
    result = proposer(system, user, schema)
    gaps = _gaps(world, scn, travelers, result)
    if not gaps:
        return result
    user = (_user_message(world, scn, dest, travelers, feedback, result)
            + "\n\n## gaps_to_fix\nYour proposal is incomplete:\n" + "\n".join(f"- {g}" for g in gaps))
    result = proposer(system, user, schema)
    gaps = _gaps(world, scn, travelers, result)
    if gaps:
        raise AgentOutputError("logistics proposal still incomplete: " + "; ".join(gaps))
    return result
