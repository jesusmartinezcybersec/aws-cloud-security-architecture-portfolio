"""Check tracked JSON artifacts, including duplicate names and nonfinite numbers."""

import json
import os
from pathlib import Path
import subprocess
import sys


def unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate member {name!r}")
        result[name] = value
    return result


def reject_constant(name):
    raise ValueError(f"invalid JSON number {name}")


def main():
    listing = subprocess.check_output(["git", "ls-files", "-z", "--", "*.json"])
    paths = [Path(os.fsdecode(name)) for name in listing.split(b"\0") if name]
    failed = False
    for path in paths:
        try:
            json.loads(path.read_bytes(), object_pairs_hook=unique_object,
                       parse_constant=reject_constant)
        except (OSError, UnicodeError, ValueError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
    print(f"Checked {len(paths)} JSON files.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
