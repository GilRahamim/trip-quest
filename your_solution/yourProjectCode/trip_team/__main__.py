"""CLI entry: python -m trip_team <command>. Add-only: register new subcommands in main()."""
import argparse
import sys


def _cmd_stage1(args) -> int:
    from trip_team import stage1
    stage1.run_and_report(args.sids)
    return 0


def _cmd_screen(args) -> int:
    from trip_team.screening import screen
    from trip_team.world import World, load_scenario
    world = World.load()
    sids = ["s1", "s2", "s3", "s4"] if args.all else args.sids
    print(f'{"scn":<4}{"dest":<5}{"allowed":<8}{"min_total":>10}  blockers')
    for sid in sids:
        scn = load_scenario(sid)
        for s in screen(world, scn):
            codes = ",".join(sorted({b.code for b in s.blockers})) or "-"
            extra = f' (ran min {s.min_by_traveler.get("ran")})' if s.dest == "LON" and "ran" in s.min_by_traveler else ""
            print(f"{sid:<4}{s.dest:<5}{str(s.allowed):<8}{s.min_total:>10}  {codes}{extra}")
    return 0


def _cmd_check(args) -> int:
    import json
    from pathlib import Path
    from trip_team import rules_engine
    from trip_team.world import World, load_scenario
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    world, scn = World.load(), load_scenario(data["scenario_id"])
    relax = frozenset(data.get("relax") or [])
    if data.get("plan"):
        plan = dict(data["plan"])
        plan.setdefault("destination", data.get("destination"))
        review = rules_engine.review_plan(world, scn, plan, relax)
    else:
        review = rules_engine.review_logistics(world, scn, data["destination"], data["logistics"], relax)
    Path(args.output).write_text(json.dumps(review.model_dump(), ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    print(f"verdict={review.verdict}, {len(review.violations)} violation(s)")
    return 0


def _cmd_agent(args) -> int:
    import json
    from pathlib import Path
    from trip_team.world import World, load_scenario
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    world, scn = World.load(), load_scenario(data["scenario_id"])
    travelers = data.get("travelers") or [t["id"] for t in scn["travelers"]]
    if args.agent == "logistics":
        from trip_team.agents import logistics
        from trip_team.checks import Violation
        feedback = [Violation(**v) for v in data.get("feedback", [])]
        out = logistics.propose(world, scn, data["destination"], travelers, feedback)
    elif args.agent == "itinerary":
        from trip_team import rules_engine
        from trip_team.agents import itinerary
        from trip_team.checks import Violation
        from trip_team.schemas import Envelope, ItineraryProposal, LogisticsProposal
        dest = data["destination"]
        logi = LogisticsProposal(**data["logistics"])
        env = (Envelope(**data["envelope"]) if data.get("envelope")
               else rules_engine.envelope(world, scn, dest, logi))
        feedback = [Violation(**v) for v in data.get("feedback", [])]
        previous = ItineraryProposal(**data["previous"]) if data.get("previous") else None
        out = itinerary.propose(world, scn, dest, travelers, logi, env, feedback, previous=previous)
    else:
        print(f"error: agent {args.agent!r} is not available yet", file=sys.stderr)
        return 2
    Path(args.output).write_text(json.dumps(out.model_dump(), ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


def _cmd_run(args) -> int:
    """Run the team on each scenario; write trip_plan_<sid>.json + trace_<sid>.json together.
    A scenario whose escalation fails writes nothing (never a partial or broken file)."""
    import json
    from trip_team import paths
    from trip_team.agents import travel_agent
    sids = ["s1", "s2", "s3", "s4"] if args.all else args.sids
    if not sids:
        print("error: give scenario ids or --all", file=sys.stderr)
        return 2
    out_dir = paths.OUTPUTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    failed = 0
    for sid in sids:
        try:
            plan, events = travel_agent.run_scenario(sid)
        except travel_agent.EscalationError as e:
            print(f"== {sid}: ESCALATION FAILED, nothing written: {e}", file=sys.stderr)
            failed += 1
            continue
        for name, data in ((f"trip_plan_{sid}.json", plan), (f"trace_{sid}.json", events)):
            (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8")
        actions = [e.get("action") for e in events]
        print(f"== {sid}: status={plan.get('status')}, {len(events)} trace events, "
              f"veto={actions.count('veto')}, escalate={actions.count('escalate')}")
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="trip_team")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("stage1", help="run the single-agent baseline")
    p.add_argument("sids", nargs="+")
    p.set_defaults(func=_cmd_stage1)

    p = sub.add_parser("screen", help="print destination screening table")
    p.add_argument("sids", nargs="*")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=_cmd_screen)

    p = sub.add_parser("check", help="run the rules engine on a logistics proposal or a full plan")
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=_cmd_check)

    p = sub.add_parser("agent", help="run one specialist agent alone on a test input")
    p.add_argument("agent", choices=["logistics", "itinerary"])
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=_cmd_agent)

    p = sub.add_parser("run", help="run the agent team on scenarios and write outputs")
    p.add_argument("sids", nargs="*")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=_cmd_run)

    for stream in (sys.stdout, sys.stderr):  # Hebrew-safe on redirected Windows output
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    from trip_team.llm import MissingApiKeyError
    try:
        return args.func(args)
    except MissingApiKeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
