"""travel_agent: the orchestrator, built as a LangGraph state graph (feasible path).

It owns order, routing, the round counter, stop and assembly, and writes every trace event
at the moment it acts. The rules engine (code, a tool) decides every verdict. The LLM here
only picks a destination among the allowed ones, writes veto notes and writes tradeoffs.
Agents never call each other: every proposal and every veto goes through this graph.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Optional, TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, create_model

from trip_team import candidates, rules_engine
from trip_team.agents import default_proposer, itinerary as itinerary_mod, logistics as logistics_mod
from trip_team.checks import Violation, soft_wishes
from trip_team.costs import CATEGORIES, plan_cost
from trip_team.llm import AgentOutputError
from trip_team.schemas import DestinationChoice, Fix, Tradeoff, VetoNote
from trip_team.trace import Trace
from trip_team.world import World, trip_dates

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
MAX_ROUNDS = 3
RECURSION_LIMIT = 50  # safety net only; the round logic is what ends the graph
OWNERS = ("logistics", "itinerary")


def _dump(obj) -> Any:
    return obj.model_dump() if hasattr(obj, "model_dump") else obj


def _sections(**parts) -> str:
    return "\n\n".join(f"## {k}\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}"
                       for k, v in parts.items())


# ---------------------------------------------------------------- LLM pieces (default agents)

def choose_destination_llm(world: World, scn: dict, screens: list, *, proposer=None) -> DestinationChoice:
    """LLM picks one of the allowed screens. The schema only accepts those destination IDs."""
    proposer = proposer or default_proposer
    allowed = tuple(s.dest for s in screens)
    schema = create_model("DestinationChoice_allowed", __base__=DestinationChoice,
                          destination=(Literal[allowed], ...))  # type: ignore[valid-type]
    user = _sections(
        task="choose_destination",
        travelers=[{"id": t["id"], "name": t["name"], "wishes": t["wishes"],
                    "personal_budget_ils": t["personal_budget_ils"]} for t in scn["travelers"]],
        budget={"group_budget_ils": scn["group_budget_ils"]},
        screens=[{"dest": s.dest, "name": world.rules["destinations"][s.dest]["name"],
                  "min_total": s.min_total, "min_by_traveler": s.min_by_traveler} for s in screens])
    return proposer((PROMPTS / "travel_agent.md").read_text(encoding="utf-8"), user, schema)


def write_tradeoffs(world: World, scn: dict, wishes: list[str], decisions: list[str], *,
                    proposer=None) -> list[Tradeoff]:
    """LLM explains the soft-wish compromises. traveler_id is limited to the scenario's IDs."""
    proposer = proposer or default_proposer
    ids = tuple(t["id"] for t in scn["travelers"])
    item = create_model("Tradeoff_scn", __base__=Tradeoff, traveler_id=(Literal[ids], ...))  # type: ignore[valid-type]
    schema = create_model("Tradeoffs", tradeoffs=(list[item], ...))
    user = _sections(task="tradeoffs",
                     travelers=[{"id": t["id"], "name": t["name"], "wishes": t["wishes"]}
                                for t in scn["travelers"]],
                     soft_wishes=wishes, decisions=decisions)
    out = proposer((PROMPTS / "travel_agent.md").read_text(encoding="utf-8"), user, schema)
    return [Tradeoff(**_dump(t)) for t in _dump(out)["tradeoffs"]]


def _city_ids(world: World, dest: str) -> dict:
    return {"transport": sorted(k for k, v in world.transport.items() if v["city"] == dest),
            "hotels": sorted(k for k, v in world.hotels.items() if v["city"] == dest),
            "activities": sorted(k for k, v in world.acts.items() if v["city"] == dest)}


def write_veto(world: World, scn: dict, dest: str, violations: list[Violation], proposal: dict, *,
               proposer=None) -> VetoNote:
    """LLM turns the rules engine's violations into a VetoNote (prompt veto_note.md).

    It never changes the verdict: the graph calls it only after the engine vetoed, and
    guard_veto_note re-checks its routing and IDs.
    """
    proposer = proposer or default_proposer
    user = _sections(violations=[v.model_dump() for v in violations], proposal=_dump(proposal),
                     candidates=_city_ids(world, dest))
    return proposer((PROMPTS / "veto_note.md").read_text(encoding="utf-8"), user, VetoNote)


# ---------------------------------------------------------------- guards (code, no LLM)

def _has_paid_activities(world: World, plan: dict) -> bool:
    for day in (plan or {}).get("days", []):
        for it in day.get("items", []):
            a = world.acts.get(it.get("activity_id"))
            if a and a["price_pp"] > 0 and it.get("traveler_ids"):
                return True
    return False


def _allowed_owners(violations: list[Violation], plan: dict, world: World) -> list[str]:
    """Owners that may fix these violations, in violation order. `either` -> both, or only
    logistics when the plan has no paid activities (cutting activities cannot help then)."""
    either = ["itinerary", "logistics"] if _has_paid_activities(world, plan) else ["logistics"]
    out: list[str] = []
    for v in violations:
        for o in (either if v.agent == "either" else [v.agent]):
            if o in OWNERS and o not in out:
                out.append(o)
    return out


def fallback_note(violations: list[Violation], plan: dict, world: Optional[World] = None) -> VetoNote:
    """Deterministic note: joined messages, owner of the first violation, no fixes."""
    owners = _allowed_owners(violations, plan, world) if world else \
        [("itinerary" if v.agent == "either" else v.agent) for v in violations if v.agent != "travel_agent"]
    return VetoNote(route_to=(owners or ["logistics"])[0],
                    summary_he="; ".join(v.message_he for v in violations), fixes=[])


def guard_veto_note(note: Optional[VetoNote], violations: list[Violation], plan: dict, world: World,
                    dest: str) -> VetoNote:
    """Enforce the routing and ID rules on an LLM note; fall back to a deterministic note."""
    if note is None or not note.summary_he.strip():
        return fallback_note(violations, plan, world)
    owners = _allowed_owners(violations, plan, world)
    route = note.route_to if note.route_to in owners else (owners or ["logistics"])[0]
    city = set().union(*_city_ids(world, dest).values())
    fixes = [f for f in note.fixes
             if all(x is None or x in city for x in (f.replace_id, f.with_id))]
    return VetoNote(route_to=route, summary_he=note.summary_he, fixes=fixes)


# ---------------------------------------------------------------- injected agents

def _with_note(proposer, note: Optional[VetoNote]):
    """Proposer wrapper: appends the travel agent's VetoNote to the specialist's user text."""
    if note is None:
        return proposer
    return lambda system, user, schema: proposer(
        system, user + "\n\n## veto_note\n" + json.dumps(note.model_dump(), ensure_ascii=False), schema)


def logistics_agent(proposer=None) -> Callable:
    """logistics(world, scn, dest, travelers, feedback, *, previous=None, note=None)."""
    def run(world, scn, dest, travelers, feedback, *, previous=None, note=None):
        return logistics_mod.propose(world, scn, dest, travelers, feedback,
                                     proposer=_with_note(proposer or default_proposer, note),
                                     previous=previous)
    return run


def itinerary_agent(proposer=None) -> Callable:
    """itinerary(world, scn, dest, travelers, logistics, envelope, feedback, *, previous=None, note=None)."""
    def run(world, scn, dest, travelers, logistics, envelope, feedback, *, previous=None, note=None):
        return itinerary_mod.propose(world, scn, dest, travelers, logistics, envelope, feedback,
                                     proposer=_with_note(proposer or default_proposer, note),
                                     previous=previous)
    return run


@dataclass
class Agents:
    """The callables the graph uses. Defaults are the LLM versions; tests pass stubs."""
    choose: Callable = choose_destination_llm            # (world, scn, allowed_screens) -> DestinationChoice
    logistics: Callable = field(default_factory=logistics_agent)
    itinerary: Callable = field(default_factory=itinerary_agent)
    tradeoffs: Callable = write_tradeoffs                # (world, scn, wishes, decisions) -> list[Tradeoff]
    veto_note: Callable = write_veto                     # (world, scn, dest, violations, proposal) -> VetoNote


@dataclass
class BuildResult:
    ok: bool
    plan: Optional[dict]
    violations: list[Violation]
    destination: Optional[str]


# ---------------------------------------------------------------- assembly (code, no LLM)

def assemble(world: World, scn: dict, dest: str, travelers: list[str], logistics, itinerary,
             tradeoffs=()) -> dict:
    """trip_plan body. documents from rules.json, budget from plan_cost (ints), never from an LLM."""
    lg, it = _dump(logistics), _dump(itinerary)
    plan = {"scenario_id": scn["scenario_id"], "status": "feasible", "destination": dest,
            "traveler_ids": list(travelers), "transport": lg.get("transport", []),
            "lodging": lg.get("lodging", []), "days": it.get("days", []),
            "documents": [dict(doc, traveler_ids=list(travelers))
                          for doc in rules_engine.documents_for(world, scn, dest)],
            "tradeoffs": [_dump(t) for t in tradeoffs]}
    cost = plan_cost(world, scn, plan)
    plan["budget"] = {"total": round(cost.total),
                      "by_category": {c: round(cost.by_category[c]) for c in CATEGORIES}}
    return plan


def _decisions(world: World, scn: dict, plan: dict) -> list[str]:
    names = {t["id"]: t["name"] for t in scn["travelers"]}
    out = []
    for lo in plan["lodging"]:
        h = world.hotels[lo["hotel_id"]]
        for room in lo["rooms"]:
            who = ", ".join(names.get(i, i) for i in room["traveler_ids"])
            out.append(f'{who}: חדר {room["room_type"]} ב-{h["id"]} ({h["name"]}, '
                       f'{"שקט" if h["quiet"] else "לא שקט"}, {h["steps"]} מדרגות)')
    return out


# ---------------------------------------------------------------- graph state and routers

class TripState(TypedDict, total=False):
    """Graph state. LangGraph passes this dict between nodes; each node returns only the keys
    it changes (the default reducer overwrites them). The trace is NOT here: the runner owns it."""
    scenario: dict
    relax: set
    travelers: list
    screens: list
    destination: Optional[str]
    logistics: Any
    itinerary: Any
    feedback: list          # violations sent to the agent that must fix them
    round: int
    result: Optional[dict]  # set once the build ends: {ok, plan, violations, destination}
    # extra keys (add-only)
    violations: list        # the last review's violations ([] = approved)
    note: Optional[VetoNote]
    route: Optional[str]
    envelope: Any
    error: Optional[Violation]  # an agent's AgentOutputError, turned into a grounding violation
    plan: Optional[dict]


def after_screen(state: dict) -> str:
    return "stop" if state.get("result") else "choose_destination"


def after_choose(state: dict) -> str:
    return "stop" if state.get("result") else "logistics"


def after_review(state: dict) -> str:
    """approve when the engine found nothing; stop at the round limit or when only the travel
    agent itself could fix it (passport, documents...); otherwise send back for a fix."""
    vs = state.get("violations") or []
    if not vs:
        return "approve"
    if state["round"] >= MAX_ROUNDS or any(v.agent == "travel_agent" for v in vs):
        return "stop"
    return "send_back"


def after_send_back(state: dict) -> str:
    return state["route"]


# ---------------------------------------------------------------- summaries (Hebrew, one line)

def _names(scn: dict, ids) -> str:
    m = {t["id"]: t["name"] for t in scn["travelers"]}
    return ", ".join(m.get(i, i) for i in ids)


def _logistics_summary(scn: dict, lg) -> str:
    lg = _dump(lg)
    tr = "; ".join(f'{t["transport_id"]} ב-{t["date"]} ({len(t["traveler_ids"])} מטיילים)'
                   for t in lg["transport"])
    rooms = "; ".join(f'{lo["hotel_id"]} {r["room_type"]}: {_names(scn, r["traveler_ids"])}'
                      for lo in lg["lodging"] for r in lo["rooms"])
    return f"תחבורה: {tr}. לינה: {rooms}"


def _itinerary_summary(it) -> str:
    days = _dump(it)["days"]
    ids = list(dict.fromkeys(x["activity_id"] for day in days for x in day["items"]))
    n = sum(len(day["items"]) for day in days)
    return f'{n} פעילויות ב-{len(days)} ימים: {", ".join(ids) or "בלי פעילויות"}'


# ---------------------------------------------------------------- the graph

def make_graph(world: World, scn: dict, trace: Trace, agents: Agents):
    """Compile the travel agent's StateGraph. Nodes are closures over world, scenario, trace and
    agents; each node logs its own trace event at the moment it acts."""

    def fail(state, violations, dest):
        return {"result": {"ok": False, "plan": None, "violations": list(violations), "destination": dest}}

    def screen(state):
        relax = state["relax"]
        trace.add("travel_agent", "propose",
                  f'מתחיל את {scn["scenario_id"]}: {_names(scn, state["travelers"])}, '
                  f'{scn["trip"]["start_date"]} עד {scn["trip"]["end_date"]}, תקציב {scn["group_budget_ils"]}. '
                  "חלוקה: logistics לתחבורה ולינה, itinerary לפעילויות, מנוע הכללים בודק כל הצעה", 1)
        screens = rules_engine.screen_destinations(world, scn, relax)
        parts = [f"{s.dest} מותר (מינימום {s.min_total})" if s.allowed
                 else f"{s.dest} חסום ({s.blockers[0].message_he})" for s in screens]
        trace.add("travel_agent", "propose", "סינון יעדים במנוע הכללים: " + "; ".join(parts), 1)
        out = {"screens": screens}
        if not any(s.allowed for s in screens):
            out.update(fail(state, [b for s in screens for b in s.blockers], None))
        return out

    def choose_destination(state):
        allowed = [s for s in state["screens"] if s.allowed]
        names = {s.dest for s in allowed}
        why = "לא התקבלה בחירה מה-LLM"
        try:
            choice = agents.choose(world, scn, allowed)
        except AgentOutputError as e:
            choice, why = None, f"בחירת היעד נכשלה ({e})"
        if choice is not None and choice.destination in names:
            dest = choice.destination
            summary = f"נבחר היעד {dest}: {choice.reason_he}"
        else:
            dest = allowed[0].dest  # screens are sorted by min_total: the cheapest allowed one
            if choice is not None:
                why = f"ה-LLM הציע {choice.destination}, שלא אושר בסינון"
            summary = f"נבחר היעד {dest} (הזול מבין המותרים, מינימום {allowed[0].min_total}): {why}"
        trace.add("travel_agent", "propose", summary, state["round"])
        return {"destination": dest}

    def logistics(state):
        prev = state.get("logistics")
        try:
            lg = agents.logistics(world, scn, state["destination"], state["travelers"],
                                  state.get("feedback") or [], previous=prev, note=state.get("note"))
        except AgentOutputError as e:
            return {"error": Violation(code="grounding", agent="logistics",
                                       message_he=f"הצעת logistics לא תקינה: {e}")}
        action = "propose" if prev is None else "revise"
        prefix = "" if prev is None else "תיקון: "
        trace.add("logistics", action, prefix + _logistics_summary(scn, lg), state["round"])
        return {"logistics": lg, "error": None, "feedback": [], "note": None}

    def itinerary(state):
        prev = state.get("itinerary")
        try:
            it = agents.itinerary(world, scn, state["destination"], state["travelers"], state["logistics"],
                                  state["envelope"], state.get("feedback") or [], previous=prev,
                                  note=state.get("note"))
        except AgentOutputError as e:
            return {"error": Violation(code="grounding", agent="itinerary",
                                       message_he=f"הצעת itinerary לא תקינה: {e}")}
        action = "propose" if prev is None else "revise"
        prefix = "" if prev is None else "תיקון: "
        trace.add("itinerary", action, prefix + _itinerary_summary(it), state["round"])
        return {"itinerary": it, "error": None, "feedback": [], "note": None}

    def veto(state, violations, proposal):
        """Log the rules engine's veto with a guarded VetoNote (the verdict is already decided)."""
        dest = state["destination"]
        if any(v.agent == "travel_agent" for v in violations):
            note = fallback_note(violations, proposal, world)
        else:
            try:
                note = agents.veto_note(world, scn, dest, violations, proposal)
            except AgentOutputError:
                note = None
            note = guard_veto_note(note, violations, proposal, world, dest)
        trace.add("travel_agent", "veto", note.summary_he, state["round"])
        return {"violations": violations, "note": note, "route": note.route_to}

    def review_logistics(state):
        if state.get("error"):
            return veto(state, [state["error"]], {})
        lg = state["logistics"]
        review = rules_engine.review_logistics(world, scn, state["destination"], lg, state["relax"])
        if review.verdict == "veto":
            return veto(state, review.violations, _dump(lg))
        env = rules_engine.envelope(world, scn, state["destination"], lg, state["relax"])
        caps = ", ".join(f"{_names(scn, [i])}: {n}" for i, n in env.per_traveler_remaining.items())
        trace.add("travel_agent", "approve",
                  f'מנוע הכללים אישר את הלוגיסטיקה ב-{state["destination"]}. מעטפת לפעילויות: '
                  f"{env.group_remaining} לקבוצה" + (f"; {caps}" if caps else ""), state["round"])
        return {"violations": [], "envelope": env}

    def review_plan(state):
        if state.get("error"):
            return veto(state, [state["error"]], {})
        plan = assemble(world, scn, state["destination"], state["travelers"], state["logistics"],
                        state["itinerary"])
        review = rules_engine.review_plan(world, scn, plan, state["relax"])
        if review.verdict == "veto":
            return veto(state, review.violations, plan)
        return {"violations": [], "plan": plan}

    def send_back(state):
        rnd, note = state["round"] + 1, state["note"]
        route = note.route_to
        feedback = [v for v in state["violations"] if v.agent in (route, "either")]
        what = "; ".join(f.instruction_he for f in note.fixes) or \
            "; ".join(sorted({v.code for v in feedback}))
        trace.add("travel_agent", "revise", f"סבב {rnd}: מחזיר ל-{route} לתיקון: {what}", rnd)
        out = {"round": rnd, "feedback": feedback}
        if route == "logistics":
            out["violations"] = []
        return out

    def assemble_node(state):
        plan = dict(state["plan"])
        wishes = soft_wishes(world, scn, plan)
        try:
            tradeoffs = agents.tradeoffs(world, scn, wishes, _decisions(world, scn, plan))
        except AgentOutputError:
            tradeoffs = [Tradeoff(traveler_id=_first_named(scn, w), issue=w,
                                  decision="נשאר כאזהרה בתוכנית", reason="לא התקבל הסבר תקין מה-LLM")
                         for w in wishes if _first_named(scn, w) is not None]
        known = set(state["travelers"])
        plan["tradeoffs"] = [_dump(t) for t in tradeoffs if _dump(t)["traveler_id"] in known]
        b = plan["budget"]
        trace.add("travel_agent", "approve",
                  f'מנוע הכללים אישר את התוכנית המלאה ל-{plan["destination"]} בלי הפרות. '
                  f'סה"כ {b["total"]} מתוך {scn["group_budget_ils"]}', state["round"])
        return {"plan": plan, "result": {"ok": True, "plan": plan, "violations": [],
                                         "destination": plan["destination"]}}

    def stop(state):
        if state.get("result"):
            return {}
        return fail(state, state.get("violations") or [], state.get("destination"))

    # StateGraph: nodes are functions over the shared state; edges say which node runs next.
    g = StateGraph(TripState)
    for name, fn in (("screen", screen), ("choose_destination", choose_destination),
                     ("logistics", logistics), ("review_logistics", review_logistics),
                     ("itinerary", itinerary), ("review_plan", review_plan),
                     ("send_back", send_back), ("assemble", assemble_node), ("stop", stop)):
        g.add_node(name, fn)
    g.set_entry_point("screen")
    # Conditional edges: a small router function reads the state and names the next node.
    g.add_conditional_edges("screen", after_screen, {"stop": "stop", "choose_destination": "choose_destination"})
    g.add_conditional_edges("choose_destination", after_choose, {"stop": "stop", "logistics": "logistics"})
    g.add_edge("logistics", "review_logistics")
    g.add_conditional_edges("review_logistics", after_review,
                            {"approve": "itinerary", "send_back": "send_back", "stop": "stop"})
    g.add_edge("itinerary", "review_plan")
    g.add_conditional_edges("review_plan", after_review,
                            {"approve": "assemble", "send_back": "send_back", "stop": "stop"})
    g.add_conditional_edges("send_back", after_send_back, {"logistics": "logistics", "itinerary": "itinerary"})
    g.add_edge("assemble", END)
    g.add_edge("stop", END)
    return g.compile()


def _first_named(scn: dict, text: str) -> str:
    for t in scn["travelers"]:
        if t["name"] in text:
            return t["id"]
    return None  # a wish that names no traveler is skipped, never attributed to the first one


def build(world: World, scn: dict, relax: set[str], travelers: list[str], trace: Trace,
          agents: Agents) -> BuildResult:
    """One full build for the scenario (screen → choose → logistics ⇄ review → itinerary ⇄ review
    → assemble), max 3 rounds. Returns ok=False with the standing violations when it cannot finish;
    escalation and alternatives are the caller's job."""
    everyone = [t["id"] for t in scn["travelers"]]
    view = scn if set(travelers) == set(everyone) else \
        dict(scn, travelers=[t for t in scn["travelers"] if t["id"] in travelers])
    graph = make_graph(world, view, trace, agents)
    state: TripState = {"scenario": view, "relax": frozenset(relax), "travelers": list(travelers),
                        "screens": [], "destination": None, "logistics": None, "itinerary": None,
                        "feedback": [], "round": 1, "result": None, "violations": [], "note": None,
                        "route": None, "envelope": None, "error": None, "plan": None}
    # invoke runs the graph to END; recursion_limit caps node steps (a safety net only).
    final = graph.invoke(state, {"recursion_limit": RECURSION_LIMIT})
    return BuildResult(**final["result"])
