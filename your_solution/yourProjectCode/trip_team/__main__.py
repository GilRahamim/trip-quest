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

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as e:  # noqa: BLE001 - clean CLI message for known config errors
        from trip_team.llm import MissingApiKeyError
        if isinstance(e, MissingApiKeyError):
            print(f"error: {e}", file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
