#!/usr/bin/env python3
"""Delete .json files that contain text but are not valid JSON.
Empty files and valid JSON files (including []) are left untouched."""

import json
import os
import sys
from pathlib import Path

base = Path(__file__).parent
result_dirs = [d for d in base.iterdir() if d.is_dir() and d.name.startswith("result")]

if not result_dirs:
    print("No folders starting with 'result' found.")
    sys.exit(0)

deleted = []
kept_invalid = []

for result_dir in sorted(result_dirs):
    for json_file in result_dir.rglob("*.json"):
        content = json_file.read_bytes()

        if not content.strip():
            # Empty file — skip
            continue

        try:
            json.loads(content)
            # Valid JSON — keep
        except json.JSONDecodeError:
            # Has text but is not valid JSON — delete
            print(f"Deleting: {json_file.relative_to(base)}")
            json_file.unlink()
            deleted.append(json_file)

print(f"\nDone. Deleted {len(deleted)} invalid JSON file(s).")
