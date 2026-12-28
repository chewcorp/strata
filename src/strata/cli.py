"""Command line for strata."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from strata.capture import MAX_EXCERPT, CaptureConflict, CaptureUsage, call_from_mapping, correct, format_report
from strata.curate import curate, format_listing, supersede
from strata.init import init, unset
from strata.recall import NO_MATCHES, recall


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="strata")
    sub = parser.add_subparsers(dest="command", required=True)
    correct_parser = sub.add_parser("correct", help="record one episodic correction")
    correct_parser.add_argument("--config", required=True, type=Path)
    correct_parser.add_argument("--replay", type=Path)
    correct_parser.add_argument("--bundle", default="episodic")
    correct_parser.add_argument("--key")
    correct_parser.add_argument("--trigger")
    correct_parser.add_argument("--title", default="")
    correct_parser.add_argument("--description", default="")
    correct_parser.add_argument("--statement", default="")
    correct_parser.add_argument("--source-id", default="")
    correct_parser.add_argument("--source-resource", default="")
    correct_parser.add_argument("--invoked-by", help="seat submitting the correction")
    correct_parser.add_argument("--source-by", help="person or system the evidence came from")
    correct_parser.add_argument("--evidence-excerpt", help=f"source text, up to {MAX_EXCERPT} characters")
    correct_parser.add_argument("--evidence-ref", help="durable source reference, requires --evidence-version")
    correct_parser.add_argument("--evidence-version", help="revision of --evidence-ref")
    correct_parser.add_argument("--verified-by", default="")
    correct_parser.add_argument("--at", default="")
    curate_parser = sub.add_parser("curate", help="list corrections or propose empirical notes")
    curate_parser.add_argument("--config", required=True, type=Path)
    curate_parser.add_argument("--out", type=Path, help="new or empty directory for the copies")
    chosen = curate_parser.add_mutually_exclusive_group()
    chosen.add_argument("--key", action="append", default=[], help="copy this correction (repeatable)")
    chosen.add_argument("--from-count", type=int, help="copy corrections with at least this count")
    chosen.add_argument("--supersede", nargs=2, metavar=("OLD", "NEW"), help="propose replacing OLD with NEW")
    recall_parser = sub.add_parser("recall", help="print the project's current memory as one pack")
    recall_parser.add_argument("--config", required=True, type=Path)
    selection = recall_parser.add_mutually_exclusive_group()
    selection.add_argument("--key", action="append", default=[], help="select a correction or note key (repeatable)")
    selection.add_argument("--query", help="select matches from okf-core search")
    init_parser = sub.add_parser("init", help="add the three bundles to a project's okf-core.toml")
    init_parser.add_argument("--config", type=Path, default=Path("okf-core.toml"))
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            lines = (init(args.config) or ["no changes"]) + unset(args.config)
            sys.stdout.write("".join(f"init: {line}\n" for line in lines))
            return 0
        if args.command == "curate":
            if args.supersede:
                if args.out is None:
                    raise CaptureUsage("--supersede needs --out")
                old, new = args.supersede
                path = supersede(args.config, old, new, out=args.out)
                sys.stdout.write(f"proposed: {path}  superseded by: {new}\n")
                return 0
            results = curate(args.config, out=args.out, keys=args.key, from_count=args.from_count)
            sys.stdout.write(format_listing(results))
            return 0
        if args.command == "recall":
            pack = recall(args.config, keys=args.key, query=args.query)
            if not pack.text:
                sys.stderr.write(NO_MATCHES)
            sys.stdout.write(pack.text)
            # Kept off standard output, which stays within the limit.
            sys.stderr.write("".join(f"left out: {path}\n" for path in pack.left_out))
            return 0
        if args.replay is not None:
            if any(value is not None for value in (
                args.key, args.trigger, args.invoked_by, args.source_by,
                args.evidence_excerpt, args.evidence_ref, args.evidence_version,
            )):
                raise CaptureUsage("pass either --replay or one correction")
            sys.stdout.write(_replay(args.config, args.replay))
            return 0
        if args.key is None or args.trigger is None:
            raise CaptureUsage("pass --replay, or pass --key and --trigger")
        outcome = correct(args.config, call_from_mapping(vars(args)))
    except CaptureConflict as exc:
        sys.stderr.write(f"correct: conflict\nreason: {exc}\nwritten: false\n")
        return 1
    except CaptureUsage as exc:
        sys.stderr.write(f"strata: {exc}\n")
        return 2
    sys.stdout.write(format_report(outcome))
    return 0


def _replay(config: Path, transcript: Path) -> str:
    if not transcript.is_file():
        raise CaptureUsage(f"transcript does not exist: {transcript}")
    reports: list[str] = []
    # JSON strings can contain literal Unicode separators such as U+2028.
    lines = transcript.read_text(encoding="utf-8").split("\n")
    for line_number, line in enumerate(lines, start=1):
        if line.strip() == "":
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CaptureUsage(f"line {line_number} is not JSON: {exc}") from exc
        reports.append(format_report(correct(config, call_from_mapping(data))))
    if not reports:
        raise CaptureUsage("transcript has no correction records")
    return "".join(reports)
