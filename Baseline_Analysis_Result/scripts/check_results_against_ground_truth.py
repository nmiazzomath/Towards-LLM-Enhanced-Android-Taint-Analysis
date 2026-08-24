#!/usr/bin/env python3
"""Compare model results against ground truth and export TP/TN/FP/FN per testcase."""

import argparse
import csv
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union


DEFAULT_GROUND_TRUTH = Path(__file__).resolve().parent / "ground_truth.json"

# Arrow characters used as method separators in reasoning fields.
# Covers ASCII '->' and common unicode arrow variants.
_ARROW_PATTERN = re.compile(r"\s*(?:->|→|⟶|⇒|➜|➡|▶)\s*")

# Mapping for mismatched testcase names between `scripts/apk` (APK layout),
# the merged results directory (data_dir), and the ground truth JSON.
#
# Example structure:
# NAME_MAPPINGS = {
#     "CategoryName": {
#         "ApkTestcaseName": {
#             "result": ("AltCategory", "AltTestcaseName"),
#             "ground_truth": ("AltCategoryForGT", "AltTestcaseNameForGT")
#         }
#     }
# }
#
# Values may omit the category and provide just a testcase string instead:
#     "result": "AltTestcaseName"
# If mapping is empty, behavior is unchanged.

NAME_MAPPINGS = {}

def _apply_mapping_for_ground_truth(category: str, testcase: str) -> Tuple[str, str]:
    """Return possibly remapped (category, testcase) for looking up ground truth."""
    cat_map = NAME_MAPPINGS.get(category, {})
    entry = cat_map.get(testcase)
    if not entry:
        return category, testcase
    gt = entry.get("ground_truth") or entry.get("result")
    if not gt:
        return category, testcase
    if isinstance(gt, tuple):
        return gt[0], gt[1]
    # single string -> same category, different testcase
    return category, str(gt)


def _find_result_file_with_mappings(data_root: Path, apk_root: Path, apk_path: Path, category: str, testcase: str) -> Tuple[Path, bool]:
    """Try to locate the merged result JSON for an APK, using NAME_MAPPINGS as fallback.

    Returns (Path, used_mapping_flag). If not found, returns (expected_path, False) where
    expected_path may not exist.
    """
    def candidate_result_paths(target_category: str, target_testcase: str) -> List[Path]:
        nested = data_root / target_category / target_testcase / f"{target_testcase}.json"
        flat = data_root / target_category / f"{target_testcase}.json"
        if nested == flat:
            return [nested]
        return [nested, flat]

    # default expected paths
    default = result_json_for_apk(data_root, apk_root, apk_path)
    for candidate in [default, data_root / category / f"{testcase}.json"]:
        if candidate.is_file():
            return candidate, False

    # Try mapping for this category/testcase
    cat_map = NAME_MAPPINGS.get(category, {})
    entry = cat_map.get(testcase)
    if not entry:
        return default, False

    mapped = entry.get("result") or entry.get("ground_truth")
    if not mapped:
        return default, False

    # mapped can be tuple (category, testcase) or single string testcase
    if isinstance(mapped, tuple):
        alt_cat, alt_tc = mapped[0], mapped[1]
    else:
        alt_cat, alt_tc = category, str(mapped)

    # Build alternative relative parts based on the apk relative path
    relative = apk_path.relative_to(apk_root).with_suffix("")
    alt_parts = list(relative.parts)
    # replace last part (testcase) with alt_tc
    if alt_parts:
        alt_parts[-1] = alt_tc
    # if mapping changed category, replace first part
    if alt_cat and alt_cat != category and len(alt_parts) > 0:
        alt_parts[0] = alt_cat

    for candidate in candidate_result_paths(alt_cat, alt_tc):
        if candidate.is_file():
            return candidate, True

    return candidate_result_paths(alt_cat, alt_tc)[0], True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare APK cases from scripts/apk against merged_results/{model_name}/ and write a CSV report."
        )
    )
    parser.add_argument(
        "--apk-dir",
        default=str(Path(__file__).resolve().parent / "apk"),
        help="Path to the apk folder to enumerate testcases from (default: scripts/apk).",
    )
    parser.add_argument(
        "--ground-truth",
        default=str(DEFAULT_GROUND_TRUTH),
        help=f"Path to ground truth JSON (default: {DEFAULT_GROUND_TRUTH})",
    )
    parser.add_argument(
        "--data-dir",
        required=True,
        help="Path to data directory (e.g., merged_results/Gemini-3_Flash). Model name is extracted from folder name.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output CSV file path. If not specified, uses generated/parsed_results/results_{model_name}_vs_ground_truth.csv",
    )
    parser.add_argument(
        "--no-label",
        action="store_true",
        help="Do not include Category and Testcase columns in the CSV output.",
    )
    parser.add_argument(
        "--relaxed",
        action="store_true",
        help=(
            "If the source does not match in the 'source' field, fall back to searching "
            "for it in the first two methods of the 'reasoning' field "
            "(methods are separated by '->' or unicode arrow characters)."
        ),
    )
    return parser.parse_args()


def load_json_file(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def sanitize_and_load_result_json(path: Path) -> List[Dict[str, Any]]:
    """
    Load a result JSON file.

    Some files may contain text before the actual JSON; this function trims any
    prefix before the first JSON token. Handles both array format and object with
    'results' field.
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

    # Handle both array and object with 'results' field
    if isinstance(parsed, dict):
        if "results" in parsed and isinstance(parsed["results"], list):
            out = parsed["results"]
        else:
            raise ValueError(f"Expected dict with 'results' field or array in {path}")
    elif isinstance(parsed, list):
        out = parsed
    else:
        raise ValueError(f"Expected JSON array or object in {path}, found {type(parsed).__name__}")

    result: List[Dict[str, Any]] = []
    for entry in out:
        if isinstance(entry, dict):
            result.append(entry)
    return result


def field_text(entry: Dict[str, Any], field: str) -> str:
    value = entry.get(field, "")
    if value is None:
        return ""
    return str(value)


def _reasoning_first_two_methods(reasoning: str) -> str:
    """
    Return a string containing only the first two method segments of a
    reasoning chain, where segments are delimited by arrow characters
    ('->', '→', '⟶', '⇒', '➜', '➡', '▶').

    If the reasoning has fewer than two segments, the whole string is returned.
    """
    parts = _ARROW_PATTERN.split(reasoning)
    return " ".join(parts[:2])


def matches_ground_truth_entry(
    result_entry: Dict[str, Any],
    gt_entry: Dict[str, Any],
    relaxed: bool = False,
) -> bool:
    gt_source = str(gt_entry.get("source", "") or "").lower()
    gt_sink = str(gt_entry.get("sink", "") or "").lower()

    if not gt_source and not gt_sink:
        return False

    result_source = field_text(result_entry, "source").lower()
    result_sink = field_text(result_entry, "sink").lower()

    source_ok = gt_source in result_source

    # --relaxed: if source did not match in the 'source' field, try the first
    # two methods of the reasoning field as a fallback.
    # The field may be called 'reason' or 'reasoning' depending on the model output.
    if not source_ok and relaxed:
        reasoning_raw = field_text(result_entry, "reason") or field_text(result_entry, "reasoning")
        reasoning_head = _reasoning_first_two_methods(reasoning_raw).lower()
        source_ok = gt_source in reasoning_head

    if len(gt_sink) == 1:
        sink_ok = (gt_sink + '(' in result_sink) and ("log" in result_sink)
    else:
        sink_ok = gt_sink in result_sink

    return source_ok and sink_ok


def compare_entries(
    result_entries: List[Dict[str, Any]],
    gt_entries: List[Dict[str, Any]],
    relaxed: bool = False,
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
            if matches_ground_truth_entry(result_entry, gt_entry, relaxed=relaxed):
                matched_idx = idx
                break

        if matched_idx is None:
            fp += 1
        else:
            tp += 1
            used_gt.add(matched_idx)

    fn += len(gt_entries) - len(used_gt)

    return tp, tn, fp, fn


def find_testcase_json_file(testcase_dir: Path, testcase_name: str) -> Path:
    """Find the {testcase_name}.json file in testcase directory."""
    json_file = testcase_dir / f"{testcase_name}.json"
    if not json_file.is_file():
        raise FileNotFoundError(
            f"Expected JSON file not found: {json_file}. "
            f"Available files: {list(testcase_dir.iterdir())}"
        )
    return json_file


def collect_apk_files(apk_root: Path) -> List[Path]:
    """Collect every APK file under the apk inventory tree."""
    if not apk_root.is_dir():
        return []

    return sorted(p for p in apk_root.rglob("*.apk") if p.is_file())


def result_json_for_apk(data_root: Path, apk_root: Path, apk_path: Path) -> Path:
    """Map an APK path to the expected merged result JSON path."""
    relative = apk_path.relative_to(apk_root).with_suffix("")
    return data_root.joinpath(*relative.parts) / f"{apk_path.stem}.json"


def safe_div(num: float, den: float) -> float:
    if den == 0:
        return 0.0
    return num / den


def main() -> None:
    args = parse_args()

    # Extract model name from the data directory folder name
    data_root = Path(args.data_dir)
    apk_root = Path(args.apk_dir)
    model_name = data_root.name

    # Determine output file path
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = Path("generated/parsed_results") / f"results_{model_name}_vs_ground_truth.csv"

    ground_truth_path = Path(args.ground_truth)

    if not ground_truth_path.is_file():
        raise SystemExit(f"Error: ground truth file not found: {ground_truth_path}")

    ground_truth = load_json_file(ground_truth_path)
    if not isinstance(ground_truth, dict):
        raise SystemExit("Error: ground truth JSON root must be an object")

    apk_files = collect_apk_files(apk_root)

    rows: List[Dict[str, Union[str, int]]] = []
    global_tp = 0
    global_tn = 0
    global_fp = 0
    global_fn = 0
    error_rows = 0
    errors_breakdown: Dict[str, int] = {}
    error_examples: List[Tuple[str, str, str]] = []

    for apk_path in apk_files:
        relative_apk = apk_path.relative_to(apk_root)
        category = relative_apk.parts[0]
        testcase = apk_path.stem

        # Allow mapping lookup for ground truth keys
        mapped_gt_cat, mapped_gt_tc = _apply_mapping_for_ground_truth(category, testcase)
        gt_testcases = ground_truth.get(mapped_gt_cat, {})
        if not isinstance(gt_testcases, dict):
            gt_testcases = {}

        gt_entries = gt_testcases.get(mapped_gt_tc, [])
        if not isinstance(gt_entries, list):
            gt_entries = []

        # Try to find result JSON, falling back to NAME_MAPPINGS if available
        result_file, used_mapping = _find_result_file_with_mappings(data_root, apk_root, apk_path, category, testcase)
        if not result_file.is_file():
            reason = "not found in results"
            row = {"tp": "x", "tn": "x", "fp": "x", "fn": "x", "error": reason}
            if not args.no_label:
                row.update({"Category": category, "Testcase": testcase})
            rows.append(row)
            error_rows += 1
            errors_breakdown[reason] = errors_breakdown.get(reason, 0) + 1
            if len(error_examples) < 10:
                # include mapping note if we tried a mapped path
                note = "mapped path tried" if used_mapping else ""
                error_examples.append((category, testcase, f"{reason} {note}".strip()))
            continue

        try:
            result_entries = sanitize_and_load_result_json(result_file)
        except Exception as e:
            # Offer to open the problematic file in a new VS Code window for correction.
            reason = f"exception: {e}"
            open_for_fix = False
            try:
                resp = input(
                    f"Error reading {result_file}: {e}\nOpen this file in a NEW VS Code window for correction and wait until closed? [y/N]: "
                )
                open_for_fix = resp.strip().lower() == "y"
            except Exception:
                open_for_fix = False

            if open_for_fix:
                try:
                    subprocess.run(["code", "--new-window", "--wait", str(result_file)], check=False)
                except FileNotFoundError:
                    print("`code` command not found; cannot open VS Code from script.")
                except Exception as ex:
                    print(f"Failed to launch VS Code: {ex}")

                # After the user closes the new VS Code window, retry parsing once
                try:
                    result_entries = sanitize_and_load_result_json(result_file)
                except Exception as e2:
                    reason = f"exception after edit: {e2}"
                    row = {"tp": "x", "tn": "x", "fp": "x", "fn": "x", "error": reason}
                    if not args.no_label:
                        row.update({"Category": category, "Testcase": testcase})
                    rows.append(row)
                    error_rows += 1
                    errors_breakdown[reason] = errors_breakdown.get(reason, 0) + 1
                    if len(error_examples) < 10:
                        error_examples.append((category, testcase, reason))
                    continue
            else:
                row = {"tp": "x", "tn": "x", "fp": "x", "fn": "x", "error": reason}
                if not args.no_label:
                    row.update({"Category": category, "Testcase": testcase})
                rows.append(row)
                error_rows += 1
                errors_breakdown[reason] = errors_breakdown.get(reason, 0) + 1
                if len(error_examples) < 10:
                    error_examples.append((category, testcase, reason))
                continue

        tp, tn, fp, fn = compare_entries(result_entries, gt_entries, relaxed=args.relaxed)
        global_tp += tp
        global_tn += tn
        global_fp += fp
        global_fn += fn

        row = {"tp": tp, "tn": tn, "fp": fp, "fn": fn}
        if not args.no_label:
            row.update({"Category": category, "Testcase": testcase})
        rows.append(row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        fieldnames = ["tp", "tn", "fp", "fn", "error"]
        if not args.no_label:
            fieldnames = ["Category", "Testcase"] + fieldnames
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    accuracy = safe_div(global_tp + global_tn, global_tp + global_tn + global_fp + global_fn)
    precision = safe_div(global_tp, global_tp + global_fp)
    recall = safe_div(global_tp, global_tp + global_fn)
    f1 = safe_div(2 * precision * recall, precision + recall)

    print(f"Wrote {len(rows)} rows to {output_path}")
    print(f"Error rows (excluded from global metrics): {error_rows}")
    if error_rows:
        print("Errors breakdown:")
        for reason, count in sorted(errors_breakdown.items(), key=lambda x: -x[1]):
            print(f"  {reason}: {count}")
        print("Example error rows (up to 10):")
        for cat, tc, reason in error_examples:
            print(f"  {cat}/{tc}: {reason}")

    print(
        "Global metrics (excluding error rows): "
        f"accuracy={accuracy:.6f}, precision={precision:.6f}, recall={recall:.6f}, f1={f1:.6f}"
    )


if __name__ == "__main__":
    main()