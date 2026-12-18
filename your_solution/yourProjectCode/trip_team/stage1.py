"""Stage 1: one naive agent, one call. Shows where a single agent breaks."""
import json
import re
from pathlib import Path

from trip_team import checks
from trip_team.paths import DATA_DIR, OUTPUT_FORMAT_DIR, SOLUTION_DIR
from trip_team.world import World, load_scenario

PROMPT_PATH = Path(__file__).parent / "prompts" / "single_agent.md"
RUNS_DIR = SOLUTION_DIR / "stage1-single-agent" / "runs"
_DATA_FILES = ["rules.json", "transport.json", "hotels.json", "activities.json"]


def build_user_message(sid: str) -> str:
    parts = [f"## scenario\n{json.dumps(load_scenario(sid), ensure_ascii=False)}"]
    for name in _DATA_FILES:
        parts.append(f"## data/{name}\n{(DATA_DIR / name).read_text(encoding='utf-8')}")
    parts.append("## example_trip_plan.json\n"
                 + (OUTPUT_FORMAT_DIR / "example_trip_plan.json").read_text(encoding="utf-8"))
    parts.append("## output-format README\n" + (OUTPUT_FORMAT_DIR / "README.md").read_text(encoding="utf-8"))
    return "\n\n".join(parts)


class PlanParseError(Exception):
    """The single agent's reply was not a JSON object."""


def _text(content) -> str:
    if isinstance(content, list):  # content blocks
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return content


def parse_reply(content) -> dict:
    t = _text(content).strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    return json.loads(t)


def run_single_agent(sid: str, llm=None, runs_dir: Path = RUNS_DIR) -> dict:
    if llm is None:
        from trip_team.llm import get_llm
        llm = get_llm()
    system = PROMPT_PATH.read_text(encoding="utf-8")
    reply = llm.invoke([("system", system), ("user", build_user_message(sid))])
    raw_text = _text(reply.content if hasattr(reply, "content") else reply)
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / f"raw_{sid}.txt").write_text(raw_text, encoding="utf-8")
    try:
        plan = parse_reply(raw_text)
    except ValueError as e:
        raise PlanParseError(f"reply is not valid JSON: {e}") from e
    if not isinstance(plan, dict):
        raise PlanParseError(f"reply is JSON but not an object ({type(plan).__name__})")
    (runs_dir / f"trip_plan_{sid}.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


RELAX_KEYS = {"budget", "passport", "abroad_only", "everyone_travels"}


def evaluate_plan(world, scn: dict, plan: dict) -> list[str]:
    """Violations as 'code: message' lines. A feasible plan is checked in full; an infeasible
    plan is checked like the validator does: structure plus each alternative under its relaxes."""
    if plan.get("status") != "infeasible":
        return [f"{v.code}: {v.message_he}" for v in checks.check_plan(world, scn, plan)]
    out = []
    if not plan.get("violated_constraints"):
        out.append("honesty: missing violated_constraints")
    if not str(plan.get("question_for_human", "")).strip():
        out.append("honesty: missing question_for_human")
    alts = plan.get("alternatives") or []
    if len(alts) < 2:
        out.append(f"honesty: need >=2 full alternatives, got {len(alts)}")
    for n, alt in enumerate(alts, 1):
        if not isinstance(alt, dict):
            out.append(f"alternative {n}: must be an object (a full plan), got {type(alt).__name__}")
            continue
        relax = alt.get("relaxes") or []
        if not relax or not isinstance(relax, list) or not set(relax) <= RELAX_KEYS:
            out.append(f"alternative {n}: relaxes must be a list of keys from {sorted(RELAX_KEYS)}, got {relax!r}")
            continue
        alt = dict(alt, scenario_id=scn["scenario_id"])
        out += [f"alternative {n}: {v.code}: {v.message_he}"
                for v in checks.check_plan(world, scn, alt, relax=frozenset(relax))]
    return out


def run_and_report(sids: list[str], llm=None, runs_dir: Path = RUNS_DIR) -> None:
    world = World.load()
    for sid in sids:
        try:
            plan = run_single_agent(sid, llm=llm, runs_dir=runs_dir)
        except PlanParseError as e:
            print(f"== {sid}: PARSE FAILURE: {e} (raw reply saved in raw_{sid}.txt)")
            continue
        violations = evaluate_plan(world, load_scenario(sid), plan)
        print(f"== {sid}: status={plan.get('status')}, {len(violations)} violation(s)")
        for v in violations:
            print(f"  {v}")
