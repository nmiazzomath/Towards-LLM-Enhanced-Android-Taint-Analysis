#!/usr/bin/env python3
"""
Traverse the results/ directory.
For each .json file containing an array of source/sink pair objects,
generate one file per unique pair: originalname_1.md, originalname_2.md, etc.
Each generated file contains _SOURCE_ and _SINK_ for that pair.
Duplicate source-sink pairs (across all files) are skipped.
"""

import os
import json
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(ROOT, "results")


def process_file(filepath, seen_pairs):
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    if not content.strip():
        return

    # Strip markdown code fences if present
    stripped = content.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        # Remove first line (```json or ```) and last line (```)
        if lines[-1].strip() == "```":
            lines = lines[1:-1]
        else:
            lines = lines[1:]
        content = "\n".join(lines)
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"  Sanitized: {os.path.relpath(filepath, ROOT)}")

    try:
        data = json.loads(content)
    except (json.JSONDecodeError, ValueError):
        return

    if not isinstance(data, list):
        return

    base, _ = os.path.splitext(filepath)
    idx = 0

    for entry in data:
        source = entry.get("source", "")
        sink = entry.get("sink", "")
        if not source or not sink:
            continue

        pair_key = (source, sink)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        idx += 1
        out_path = f"{base}_{idx}.txt"
        out_content = f"{source} -> _SOURCE_\n{sink} -> _SINK_\n"
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(out_content)
        print(f"  Created: {os.path.relpath(out_path, ROOT)}")


def main():
    count = 0
    # Group files by their containing directory
    dirs = {}
    for dirpath, _, filenames in os.walk(RESULTS_DIR):
        for fname in sorted(filenames):
            if not fname.endswith('.json'):
                continue
            dirs.setdefault(dirpath, []).append(fname)

    for dirpath, filenames in dirs.items():
        seen_pairs = set()
        for fname in filenames:
            filepath = os.path.join(dirpath, fname)
            process_file(filepath, seen_pairs)
            count += 1
    print(f"\nProcessed {count} .json files.")


if __name__ == '__main__':
    main()
