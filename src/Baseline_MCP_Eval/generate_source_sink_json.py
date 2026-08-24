#!/usr/bin/env python3
"""Generate source/sink JSON template from apk/{category}/{testcase}.apk tree."""

import argparse
import json
from pathlib import Path


def build_template(apk_root: Path) -> dict:
    """Build {category: {testcase: [{source, sink}]}} from APK files."""
    result = {}

    for apk_file in sorted(apk_root.rglob("*.apk")):
        rel_parts = apk_file.relative_to(apk_root).parts
        if len(rel_parts) < 2:
            # Expect at least category/testcase.apk
            continue

        category = rel_parts[0]
        testcase = apk_file.stem

        if category not in result:
            result[category] = {}

        if testcase not in result[category]:
            result[category][testcase] = [{"source": "", "sink": ""}]

    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Scan apk/{category}/{testcase}.apk and generate a JSON template "
            "with empty source/sink pairs."
        )
    )
    parser.add_argument(
        "--apk-dir",
        default="apk",
        help="Path to apk root directory (default: apk)",
    )
    parser.add_argument(
        "--output",
        default="prompt/source_sink_pairs.generated.json",
        help="Output JSON file path (default: prompt/source_sink_pairs.generated.json)",
    )
    args = parser.parse_args()

    apk_root = Path(args.apk_dir)
    if not apk_root.is_dir():
        raise SystemExit(f"Error: directory not found: {apk_root}")

    data = build_template(apk_root)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Generated JSON: {output_path}")
    print(f"Categories: {len(data)}")
    print(f"Total testcases: {sum(len(v) for v in data.values())}")


if __name__ == "__main__":
    main()
