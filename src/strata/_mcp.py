"""Private stdin/stdout bridge for the Go corrections adapter."""

import json
import sys
from dataclasses import asdict

from strata.capture import CaptureCall, CaptureUsage, Refused, _layers, _load, _write_root, correct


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
            entries = []
            for path in sorted(root.glob("*.md")):
                if path.stem in {"index", "log"} or not path.is_file():
                    continue
                if operation == "get" and path.stem != args["key"]:
                    continue
                entry = asdict(_load(path, path.stem))
                entry["count"] = len(entry["sources"])
                entry["invocations"] = entry.pop("extras").get("invocations", {})
                entries.append(entry)
            if operation == "get" and not entries:
                print(json.dumps({"error": "correction not found"}))
                return
            output = entries[0] if operation == "get" else {"corrections": entries}
        print(json.dumps({"result": output}))
    except CaptureUsage:
        print(json.dumps({"error": "episodic capture refused the request"}))


if __name__ == "__main__":
    main()
