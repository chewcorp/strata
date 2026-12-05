"""Command line for strata."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from strata.capture import CaptureUsage, call_from_mapping, capture, format_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="strata")
    sub = parser.add_subparsers(dest="command", required=True)
    capture_parser = sub.add_parser("capture", help="record one episodic correction")
    capture_parser.add_argument("--config", required=True, type=Path)
    capture_parser.add_argument("--replay", type=Path)
    capture_parser.add_argument("--bundle", default="episodic")
    capture_parser.add_argument("--key")
    capture_parser.add_argument("--trigger")
    capture_parser.add_argument("--title", default="")
    capture_parser.add_argument("--description", default="")
    capture_parser.add_argument("--statement", default="")
    capture_parser.add_argument("--source-id", default="")
    capture_parser.add_argument("--source-resource", default="")
    capture_parser.add_argument("--verified-by", default="")
    capture_parser.add_argument("--at", default="")
    args = parser.parse_args(argv)
    try:
        if args.replay is not None:
            if args.key is not None or args.trigger is not None:
                raise CaptureUsage("pass either --replay or one capture")
            sys.stdout.write(_replay(args.config, args.replay))
            return 0
        if args.key is None or args.trigger is None:
            raise CaptureUsage("pass --replay, or pass --key and --trigger")
        outcome = capture(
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
        reports.append(format_report(capture(config, call_from_mapping(data))))
    if not reports:
        raise CaptureUsage("transcript has no capture records")
    return "".join(reports)
