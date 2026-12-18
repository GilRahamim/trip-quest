"""Rules engine: deterministic code (a tool, not an agent) that decides every verdict.

Built on screening.screen, checks.check_plan and costs.plan_cost. No LLM, no langchain.
Use review_plan only for feasible plan bodies (see stage1.evaluate_plan for infeasible ones).
"""
from trip_team.checks import check_plan
from trip_team.costs import plan_cost
from trip_team.schemas import Envelope, Review
from trip_team.screening import DestinationScreen, screen
from trip_team.world import World


def _dump(obj) -> dict:
    return obj if isinstance(obj, dict) else obj.model_dump()


def documents_for(world: World, scn: dict, dest: str) -> list:
    """Documents required by the destination for every traveler (computed in code)."""
    ids = [t["id"] for t in scn["travelers"]]
    return [{"doc_id": doc, "traveler_ids": list(ids)}
            for doc in world.rules["destinations"][dest]["documents"]]


def _logistics_body(world: World, scn: dict, dest: str, logistics) -> dict:
    lg = _dump(logistics)
    return {"destination": dest, "traveler_ids": [t["id"] for t in scn["travelers"]],
            "transport": lg.get("transport", []), "lodging": lg.get("lodging", []),
            "documents": documents_for(world, scn, dest)}


def _review(violations: list) -> Review:
    return Review(verdict="veto" if violations else "approve", violations=violations)


def screen_destinations(world: World, scn: dict, relax=frozenset()) -> list[DestinationScreen]:
    return screen(world, scn, frozenset(relax))


def review_logistics(world: World, scn: dict, dest: str, proposal, relax=frozenset()) -> Review:
    body = _logistics_body(world, scn, dest, proposal)
    return _review(check_plan(world, scn, body, frozenset(relax), scope="logistics"))


def review_plan(world: World, scn: dict, plan: dict, relax=frozenset()) -> Review:
    return _review(check_plan(world, scn, plan, frozenset(relax), scope="full"))


def envelope(world: World, scn: dict, dest: str, logistics, relax=frozenset()) -> Envelope:
    """Budget left for activities after transport, lodging, documents and local transport."""
    cost = plan_cost(world, scn, _logistics_body(world, scn, dest, logistics))
    per = {t["id"]: max(0, round(t["personal_budget_ils"] - cost.per_traveler.get(t["id"], 0)))
           for t in scn["travelers"] if t.get("personal_budget_ils") is not None}
    return Envelope(group_remaining=max(0, round(scn["group_budget_ils"] - cost.total)),
                    per_traveler_remaining=per)
