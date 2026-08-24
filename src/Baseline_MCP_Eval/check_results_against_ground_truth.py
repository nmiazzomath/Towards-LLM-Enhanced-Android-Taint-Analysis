#!/usr/bin/env python3
"""Compare tool results against ground truth and export TP/TN/FP/FN per testcase."""

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare JSON files in results/{category}/{testcase}/ against ground truth "
            "and write a CSV report."
        )
    )
    parser.add_argument(
        "--ground-truth",
        default="ground_truth.json",
        help="Path to ground truth JSON (default: ground_truth.json)",
    )
    parser.add_argument(
        "--results-dir",
        default="results",
        help="Path to results root directory (default: results)",
    )
    parser.add_argument(
        "--output",
        default="results_vs_ground_truth.csv",
        help="Output CSV file path (default: results_vs_ground_truth.csv)",
    )
    return parser.parse_args()


def load_json_file(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def sanitize_and_load_result_json(path: Path) -> List[Dict[str, Any]]:
    """
    Load a result JSON file.

    Some files may contain text before the actual JSON; this function trims any
    prefix before the first JSON token and rewrites the file with valid JSON.
    """
    with path.open("r", encoding="utf-8-sig") as f:
        raw = f.read()

    left_brace = raw.find("{")
    left_bracket = raw.find("[")
    starts = [idx for idx in (left_brace, left_bracket) if idx >= 0]
    if not starts:
        raise ValueError(f"No JSON start token found in {path}")

    start = min(starts)
    trimmed = raw[start:]

    decoder = json.JSONDecoder()
    parsed, end = decoder.raw_decode(trimmed)
    trailing = trimmed[end:].strip()

    if start != 0 or trailing:
        with path.open("w", encoding="utf-8") as f:
            json.dump(parsed, f, indent=2, ensure_ascii=False)
            f.write("\n")

    if not isinstance(parsed, list):
        raise ValueError(f"Expected JSON array in {path}, found {type(parsed).__name__}")

    out: List[Dict[str, Any]] = []
    for entry in parsed:
        if isinstance(entry, dict):
            out.append(entry)
    return out


def entry_text(entry: Dict[str, Any]) -> str:
    return json.dumps(entry, ensure_ascii=False)


def field_text(entry: Dict[str, Any], field: str) -> str:
    value = entry.get(field, "")
    if value is None:
        return ""
    return str(value)


def matches_ground_truth_entry(result_entry: Dict[str, Any], gt_entry: Dict[str, Any]) -> bool:
    gt_source = str(gt_entry.get("source", "") or "")
    gt_sink = str(gt_entry.get("sink", "") or "")

    if not gt_source and not gt_sink:
        return False

    result_source = field_text(result_entry, "source")
    result_sink = field_text(result_entry, "sink")
    whole_entry = entry_text(result_entry)

    source_ok = (gt_source in result_source) or (gt_source in whole_entry)

    if len(gt_sink) == 1:
        sink_ok = ((gt_sink in result_sink) or (gt_sink in whole_entry)) and (
            "Log" in whole_entry or "log" in whole_entry
        )
    else:
        sink_ok = (gt_sink in result_sink) or (gt_sink in whole_entry)

    return source_ok and sink_ok


def compare_entries(
    result_entries: List[Dict[str, Any]],
    gt_entries: List[Dict[str, Any]],
) -> Tuple[int, int, int, int]:
    """
    Return (tp, tn, fp, fn).

    Rules implemented exactly as requested:
    - result == [] and gt == [] => tn = 1
    - one TP per matched result-ground-truth pair
    - one FP per unmatched result entry
    - one FN per unmatched ground-truth entry
    TN is 1 only when both result and ground truth are empty.
    """
    if not result_entries and not gt_entries:
        return 0, 1, 0, 0

    tp = 0
    tn = 0
    fp = 0
    fn = 0

    used_gt = set()

    for result_entry in result_entries:
        matched_idx = None
        for idx, gt_entry in enumerate(gt_entries):
            if idx in used_gt:
                continue
            if matches_ground_truth_entry(result_entry, gt_entry):
                matched_idx = idx
                break

        if matched_idx is None:
            fp += 1
        else:
            tp += 1
            used_gt.add(matched_idx)

    fn += len(gt_entries) - len(used_gt)

    return tp, tn, fp, fn


def find_single_json_file(testcase_dir: Path) -> Path:
    json_files = sorted(p for p in testcase_dir.iterdir() if p.is_file() and p.suffix == ".json")
    if not json_files:
        raise FileNotFoundError(f"No JSON file found in testcase directory: {testcase_dir}")
    return json_files[0]


def collect_result_testcases(results_root: Path) -> Dict[str, Dict[str, Path]]:
    structure: Dict[str, Dict[str, Path]] = {}
    if not results_root.is_dir():
        return structure

    for category_dir in sorted(p for p in results_root.iterdir() if p.is_dir()):
        category = category_dir.name
        structure[category] = {}

        for testcase_dir in sorted(p for p in category_dir.iterdir() if p.is_dir()):
            structure[category][testcase_dir.name] = testcase_dir

    return structure


def safe_div(num: float, den: float) -> float:
    if den == 0:
        return 0.0
    return num / den


def main() -> None:
    args = parse_args()

    ground_truth_path = Path(args.ground_truth)
    results_root = Path(args.results_dir)
    output_path = Path(args.output)

    if not ground_truth_path.is_file():
        raise SystemExit(f"Error: ground truth file not found: {ground_truth_path}")

    ground_truth = load_json_file(ground_truth_path)
    if not isinstance(ground_truth, dict):
        raise SystemExit("Error: ground truth JSON root must be an object")

    result_structure = collect_result_testcases(results_root)

    categories = sorted(set(ground_truth.keys()) | set(result_structure.keys()))

    rows: List[Dict[str, Union[str, int]]] = []
    global_tp = 0
    global_tn = 0
    global_fp = 0
    global_fn = 0
    error_rows = 0

    for category in categories:
        category_in_gt = category in ground_truth
        category_in_results = category in result_structure

        gt_testcases = ground_truth.get(category, {})
        if not isinstance(gt_testcases, dict):
            gt_testcases = {}

        res_testcases = result_structure.get(category, {})
        testcases = sorted(set(gt_testcases.keys()) | set(res_testcases.keys()))

        for testcase in testcases:
            testcase_in_gt = testcase in gt_testcases
            testcase_in_results = testcase in res_testcases

            # Missing category/testcase mapping on one side is an error row.
            if (
                not category_in_gt
                or not category_in_results
                or not testcase_in_gt
                or not testcase_in_results
            ):
                rows.append(
                    {
                        "Category": category,
                        "Testcase": testcase,
                        "tp": "x",
                        "tn": "x",
                        "fp": "x",
                        "fn": "x",
                    }
                )
                error_rows += 1
                continue

            gt_entries = gt_testcases.get(testcase, [])
            if not isinstance(gt_entries, list):
                gt_entries = []

            testcase_dir = res_testcases.get(testcase)
            if testcase_dir is None:
                rows.append(
                    {
                        "Category": category,
                        "Testcase": testcase,
                        "tp": "x",
                        "tn": "x",
                        "fp": "x",
                        "fn": "x",
                    }
                )
                error_rows += 1
                continue

            try:
                result_file = find_single_json_file(testcase_dir)
                result_entries = sanitize_and_load_result_json(result_file)
            except Exception:
                rows.append(
                    {
                        "Category": category,
                        "Testcase": testcase,
                        "tp": "x",
                        "tn": "x",
                        "fp": "x",
                        "fn": "x",
                    }
                )
                error_rows += 1
                continue

            tp, tn, fp, fn = compare_entries(result_entries, gt_entries)
            global_tp += tp
            global_tn += tn
            global_fp += fp
            global_fn += fn

            rows.append(
                {
                    "Category": category,
                    "Testcase": testcase,
                    "tp": tp,
                    "tn": tn,
                    "fp": fp,
                    "fn": fn,
                }
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["Category", "Testcase", "tp", "tn", "fp", "fn"])
        writer.writeheader()
        writer.writerows(rows)

    accuracy = safe_div(global_tp + global_tn, global_tp + global_tn + global_fp + global_fn)
    precision = safe_div(global_tp, global_tp + global_fp)
    recall = safe_div(global_tp, global_tp + global_fn)
    f1 = safe_div(2 * precision * recall, precision + recall)

    print(f"Wrote {len(rows)} rows to {output_path}")
    print(f"Error rows (excluded from global metrics): {error_rows}")
    print(
        "Global metrics (excluding error rows): "
        f"accuracy={accuracy:.6f}, precision={precision:.6f}, recall={recall:.6f}, f1={f1:.6f}"
    )


if __name__ == "__main__":
    main()