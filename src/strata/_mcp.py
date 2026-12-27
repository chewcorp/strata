"""Private stdin/stdout bridge for the Go corrections adapter."""

import json
import sys
from dataclasses import asdict

from strata.capture import (
    CaptureCall,
    CaptureUsage,
    Refused,
    _layers,
    _write_root,
    correct,
    list_corrections,
    load_correction,
)


def main() -> None:
    config, operation = sys.argv[1:]
    args = json.load(sys.stdin)
    try:
        if operation == "record":
            result = correct(config, CaptureCall(trigger="explicit", **args))
            if isinstance(result, Refused):
                raise CaptureUsage(result.reason)
            output = asdict(result)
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
    except CaptureUsage:
        print(json.dumps({"error": "episodic capture refused the request"}))


def _public(entry: object) -> dict:
    payload = asdict(entry)
    # Keep the adapter's source contract limited to the original citation.
    payload["sources"] = [{"id": s["id"], "resource": s["resource"]} for s in payload["sources"]]
    payload["count"] = len(payload["sources"])
    payload["invocations"] = payload.pop("extras").get("invocations", {})
    return payload


if __name__ == "__main__":
    main()
