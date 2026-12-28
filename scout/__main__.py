"""Run with python -m scout. No credentials required."""
import argparse
import json
from pathlib import Path
import sys

from .engine import PROVIDERS, Scout, validate
from .storage import atomic_write, save


def report(output, data):
    template = Path(__file__).with_name("web").joinpath("report.html").read_text(encoding="utf-8")
    if template.count("__SCOUT_JSON__") != 1:
        raise ValueError("Report template missing data marker")
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    save(output / "report.json", data)
    atomic_write(output / "report.html", template.replace("__SCOUT_JSON__", payload))


def positive(n):
    n = int(n)
    if n < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return n


def main(argv=None):
    parser = argparse.ArgumentParser(prog="scout", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Rank topics from a JSON brief")
    run.add_argument("brief", type=Path)
    search = commands.add_parser("search", help="Explore a catalog without writing a brief")
    search.add_argument("query")
    search.add_argument("--provider", choices=list(PROVIDERS), default="commons")
    search.add_argument("--limit", type=int, choices=range(1, 11), default=5)
    search.add_argument("--title-contains", help="Allow a matching title to cover this shot")
    for sub in (run, search):
        sub.add_argument("--output", type=Path, default=Path("library") if sub is run else Path("searches"))
        sub.add_argument("--max-mb", type=positive, default=40, help="Total source transfer ceiling in MB")
        sub.add_argument("--offline", action="store_true", help="Read previously discovered files and metadata only")
        sub.add_argument("--refresh", action="store_true", help="Ignore the 24-hour search cache")
        sub.add_argument("--download", action="store_true", help="Import qualifying silent videos within the ceiling")
    args = parser.parse_args(argv)
    if args.offline and (args.download or args.refresh):
        parser.error("--offline cannot be combined with --download or --refresh")
    try:
        if args.command == "run":
            config = json.loads(args.brief.read_text(encoding="utf-8"))
        else:
            source = dict(provider=args.provider, query=args.query, limit=args.limit)
            if args.title_contains:
                source["title_contains"] = args.title_contains
            config = {"topics": [dict(id="search", work=args.provider.upper(), title=args.query,
                                      needs=[dict(label=args.query, kind="scene", searches=[source])])]}
        validate(config)
        scout = Scout(args.output, download=args.download, max_bytes=args.max_mb * 1_000_000,
                      offline=args.offline, refresh=args.refresh)
        data = scout.run(config)
        report(args.output, data)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    failures = 0
    for t in data["topics"]:
        print("{status:7} {covered}/{required}  {title}".format(**t))
        for need in t["needs"]:
            for msg in need["errors"]:
                print("  " + msg, file=sys.stderr)
                failures += int(not msg.endswith("— no video results"))
            for source in need["sources"]:
                if args.command == "search":
                    print("  %s  %s" % (source["status"], source["title"]))
                if source["status"] == "failed":
                    print("  %s: %s" % (source["title"], source["issue"]), file=sys.stderr)
                    failures += 1
    print("Source bytes transferred: %s" % data["downloaded_bytes"])
    print((args.output / "report.html").resolve())
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
