"""Command line for strata."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from strata.analyze import analyze
from strata.capture import CaptureUsage, call_from_mapping, correct, format_report
from strata.claude_code import read_transcript
from strata.curate import curate, format_curation
from strata.init import init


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
    correct_parser.add_argument("--verified-by", default="")
    correct_parser.add_argument("--at", default="")
    analyze_parser = sub.add_parser("analyze", help="find corrections in a finished Claude Code transcript")
    analyze_parser.add_argument("transcript", type=Path)
    analyze_parser.add_argument("--config", required=True, type=Path)
    analyze_parser.add_argument(
        "--verified-by", required=True, help="person who verified the correction, human:<id>"
    )
    curate_parser = sub.add_parser("curate", help="copy repeated corrections into empirical notes for review")
    curate_parser.add_argument("--config", required=True, type=Path)
    curate_parser.add_argument(
        "--out", required=True, type=Path, help="new or empty directory for the copied notes"
    )
    init_parser = sub.add_parser("init", help="add the three bundles to a project's okf-core.toml")
    init_parser.add_argument("--config", type=Path, default=Path("okf-core.toml"))
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            sys.stdout.write("".join(f"init: {line}\n" for line in init(args.config) or ["no changes"]))
            return 0
        if args.command == "curate":
            sys.stdout.write(format_curation(curate(args.config, args.out)))
            return 0
        if args.command == "analyze":
            results = analyze(
                args.config, read_transcript(args.transcript), verified_by=args.verified_by
            )
            sys.stdout.write("".join(map(format_report, results)) or "analyze: no corrections\n")
            return 0
        if args.replay is not None:
            if args.key is not None or args.trigger is not None:
                raise CaptureUsage("pass either --replay or one correction")
            sys.stdout.write(_replay(args.config, args.replay))
            return 0
        if args.key is None or args.trigger is None:
            raise CaptureUsage("pass --replay, or pass --key and --trigger")
        outcome = correct(
            args.config,
            call_from_mapping(
                {
                    "trigger": args.trigger,
                    "bundle": args.bundle,
                    "key": args.key,
                    "title": args.title,
                    "description": args.description,
                    "statement": args.statement,
                    "source_id": args.source_id,
                    "source_resource": args.source_resource,
                    "verified_by": args.verified_by,
                    "at": args.at,
                }
            ),
        )
    except CaptureUsage as exc:
        sys.stderr.write(f"strata: {exc}\n")
        return 2
    sys.stdout.write(format_report(outcome))
    return 0


def _replay(config: Path, transcript: Path) -> str:
    if not transcript.is_file():
        raise CaptureUsage(f"transcript does not exist: {transcript}")
    reports: list[str] = []
    lines = transcript.read_text(encoding="utf-8").splitlines()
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
