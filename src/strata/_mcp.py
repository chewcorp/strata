"""Private stdin/stdout bridge for the Go corrections adapter."""

import json
import sys
from dataclasses import asdict

from strata.capture import (
    CaptureCall,
    CaptureConflict,
    CaptureUsage,
    Refused,
    _layers,
    _ranked,
    _write_root,
    correct,
    format_report,
    list_corrections,
    load_correction,
)
from strata.recall import _settings, recall


def main() -> None:
    config, operation = sys.argv[1:]
    args = json.load(sys.stdin)
    try:
        if operation == "record":
            args.setdefault("trigger", "explicit")  # Approved sources use the original tool.
            result = correct(config, CaptureCall(**args))
            if isinstance(result, Refused):
                if result.trigger == "writable":
                    print(json.dumps({"error": format_report(result)}))
                    return
                raise CaptureUsage(result.reason)
            output = asdict(result)
        elif operation == "recall":
            output = _pack(config, args)
        else:
            root = _write_root(_layers(config), "episodic")
            if isinstance(root, Refused):
                raise CaptureUsage(root.reason)
            if operation == "get":
                found = load_correction(root, args["key"])
                if found is None:
                    print(json.dumps({"error": "correction not found"}))
                    return
                output = _public(found)
            else:
                output = {"corrections": [_public(entry) for entry in list_corrections(root)]}
        print(json.dumps({"result": output}))
    except CaptureConflict:
        print(json.dumps({"error": "correct: conflict\nreason: different evidence\nwritten: false\n"}))
    except CaptureUsage:
        print(json.dumps({"error": "episodic capture refused the request"}))


def _pack(config: str, args: dict) -> dict:
    pack = recall(config, **args)
    # Keep CLI text identical. Bound the separate provenance by the same limit.
    output = {"text": pack.text, "left_out": pack.left_out, "occurrences": []}
    if pack.episodic_keys:
        root = _layers(config).episodic
        remaining = _settings(config)["limit_characters"]
        for key in pack.episodic_keys:
            for entry in _ranked(root, key):
                occurrence = _public(entry, evidence=True)
                # Match the bridge JSON. Count brackets first, then ", " per extra item.
                remaining -= len(json.dumps(occurrence)) + 2
                if remaining < 0:
                    output["provenance_truncated"] = True
                    return output
                output["occurrences"].append(occurrence)
    return output


def _public(entry: object, *, evidence: bool = False) -> dict:
    payload = asdict(entry)
    if not evidence:  # Preserve the original list/get response.
        payload["sources"] = [{"id": s["id"], "resource": s["resource"]} for s in payload["sources"]]
    payload["count"] = len(payload["sources"])
    payload["invocations"] = payload.pop("extras").get("invocations", {})
    return payload


if __name__ == "__main__":
    main()
