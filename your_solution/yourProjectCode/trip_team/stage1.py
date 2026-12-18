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


def parse_reply(text) -> dict:
    if isinstance(text, list):  # content blocks
        text = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in text)
    t = text.strip()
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
    raw = reply.content if hasattr(reply, "content") else reply
    raw_text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / f"raw_{sid}.txt").write_text(raw_text, encoding="utf-8")
    plan = parse_reply(raw)
    (runs_dir / f"trip_plan_{sid}.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def run_and_report(sids: list[str]) -> None:
    world = World.load()
    for sid in sids:
        plan = run_single_agent(sid)
        violations = checks.check_plan(world, load_scenario(sid), plan)
        print(f"== {sid}: {len(violations)} violation(s)")
        for v in violations:
            print(f"  [{v.code}] {v.agent}: {v.message_he}")
