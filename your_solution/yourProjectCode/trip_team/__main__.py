"""CLI entry: python -m trip_team <command>. Add-only: register new subcommands in main()."""
import argparse
import sys


def _cmd_stage1(args) -> int:
    from trip_team import stage1
    stage1.run_and_report(args.sids)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="trip_team")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("stage1", help="run the single-agent baseline")
    p.add_argument("sids", nargs="+")
    p.set_defaults(func=_cmd_stage1)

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
