#!/usr/bin/env python3
"""Run majority generation + checks + LaTeX macro export for all models."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


MODEL_NAME_TO_MACRO = {
    "gemini-3-flash-preview": "GeminiFlash",
    "gemini-3-pro-preview": "GeminiPro",
    "glm-4_7-flash": "GLM",
    "qwen3_5_27b": "Qwen",
    "flowdroid": "FD",
}

MACRO_TO_TITLE = {
    "GeminiFlash": "Gemini-3 Flash",
    "GeminiPro": "Gemini-3 Pro",
    "GLM": "GLM-4.7 Flash",
    "Qwen": "Qwen3.5 27B",
}

CATEGORY_TO_SUFFIX = {
    "Aliasing": "Aliasing",
    "AndroidSpecific": "AndroidSpecific",
    "ArraysAndLists": "ArraysAndLists",
    "Callbacks": "Callbacks",
    "DynamicLoading": "DynamicLoading",
    "EmulatorDetection": "EmulatorDetection",
    "FieldAndObjectSensitivity": "FieldAndObject",
    "GeneralJava": "GeneralJava",
    "ImplicitFlows": "ImplicitFlows",
    "InterComponentCommunication": "ICC",
    "Lifecycle": "Lifecycle",
    "Native": "Native",
    "Reflection": "Reflection",
    "Reflection_ICC": "ReflectionCC",
    "SelfModification": "SelfModification",
    "Threading": "Threading",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate majority JSONs, compare against GT, and export LaTeX macros."
    )
    parser.add_argument("--root-dir", default=None, help="Project root (default: parent of scripts)")
    parser.add_argument("--raw-results-dir", default="raw_results")
    parser.add_argument("--data-dir", default="generated/merged_results")
    parser.add_argument("--parsed-results-dir", default="generated/parsed_results")
    parser.add_argument("--corrected-dir", default="corrected")
    parser.add_argument("--macros-file", default="latex/rq_macros.tex")
    return parser.parse_args()


def sanitize_filename(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ["-", "_"] else "_" for ch in str(value))
    return safe.strip("_")


def run_cmd(cmd: List[str], cwd: Path) -> None:
    print("[CMD]", " ".join(cmd))
    subprocess.run(cmd, cwd=str(cwd), check=True)


def safe_div(num: float, den: float) -> float:
    if den == 0:
        return 0.0
    return num / den


def fmt_num(value: float) -> str:
    return f"{value:.2f}"


def wrap_bold_if_needed(value: str, make_bold: bool) -> str:
    if value == "XX":
        return value
    return f"\\textbf{{{value}}}" if make_bold else value


def parse_float_or_none(value: str) -> Optional[float]:
    try:
        return float(value)
    except Exception:
        return None


def pick_winners(values_by_key: Dict[str, str]) -> Dict[str, bool]:
    numeric: Dict[str, float] = {}
    for key, value in values_by_key.items():
        parsed = parse_float_or_none(value)
        if parsed is not None:
            numeric[key] = parsed

    if not numeric:
        return {key: False for key in values_by_key}

    best = max(numeric.values())
    winners = {}
    for key in values_by_key:
        winners[key] = key in numeric and abs(numeric[key] - best) < 1e-12
    return winners


def load_csv_metrics(csv_path: Path) -> Optional[Dict[str, object]]:
    if not csv_path.is_file():
        return None

    total = {"tp": 0, "tn": 0, "fp": 0, "fn": 0}
    by_category: Dict[str, Dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})

    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                tp = int(row["tp"])
                tn = int(row["tn"])
                fp = int(row["fp"])
                fn = int(row["fn"])
            except Exception:
                continue

            category = row.get("Category", "")

            total["tp"] += tp
            total["tn"] += tn
            total["fp"] += fp
            total["fn"] += fn

            by_category[category]["tp"] += tp
            by_category[category]["fp"] += fp
            by_category[category]["fn"] += fn

    precision = safe_div(total["tp"], total["tp"] + total["fp"])
    recall = safe_div(total["tp"], total["tp"] + total["fn"])
    f1 = safe_div(2 * precision * recall, precision + recall)

    category_f1: Dict[str, float] = {}
    for category, counts in by_category.items():
        c_precision = safe_div(counts["tp"], counts["tp"] + counts["fp"])
        c_recall = safe_div(counts["tp"], counts["tp"] + counts["fn"])
        category_f1[category] = safe_div(2 * c_precision * c_recall, c_precision + c_recall)

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "category_f1": category_f1,
    }


def build_model_csv_map(corrected_dir: Path, parsed_results_dir: Path) -> Dict[str, Path]:
    mapping: Dict[str, Path] = {}
    for model_name, macro_name in MODEL_NAME_TO_MACRO.items():
        csv_name = f"results_{model_name}_vs_ground_truth.csv"
        # Check corrected directory first, then fall back to parsed_results
        corrected_path = corrected_dir / csv_name
        parsed_path = parsed_results_dir / csv_name
        mapping[macro_name] = corrected_path if corrected_path.is_file() else parsed_path
    return mapping


def generate_macros(corrected_dir: Path, parsed_results_dir: Path, macros_file: Path) -> None:
    model_csv_map = build_model_csv_map(corrected_dir, parsed_results_dir)
    metrics_by_macro: Dict[str, Optional[Dict[str, object]]] = {}
    for macro_name, csv_path in model_csv_map.items():
        metrics_by_macro[macro_name] = load_csv_metrics(csv_path)

    best_macro_name = None
    best_f1_value = None
    for macro_name in ["FD", "GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
        metrics = metrics_by_macro.get(macro_name)
        if not metrics:
            continue
        current_f1 = metrics["f1"]  # type: ignore[index]
        if best_f1_value is None or current_f1 > best_f1_value:
            best_macro_name = macro_name
            best_f1_value = current_f1

    lines: List[str] = []
    lines.append("% Auto-generated by scripts/run_all_majority_and_check.py")
    lines.append("% Model name association (simplified -> parsed_results CSV):")
    for macro_name in ["FD", "GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
        csv_path = model_csv_map.get(macro_name)
        if csv_path:
            lines.append(f"% {macro_name} -> {csv_path.name}")
    lines.append("")

    # Overall winners per metric, considering all models.
    overall_metric_values: Dict[str, Dict[str, str]] = {
        "Precision": {},
        "Recall": {},
        "Fone": {},
    }

    for macro_name in ["FD", "GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
        metrics = metrics_by_macro.get(macro_name)
        if metrics is None:
            overall_metric_values["Precision"][macro_name] = "XX"
            overall_metric_values["Recall"][macro_name] = "XX"
            overall_metric_values["Fone"][macro_name] = "XX"
        else:
            overall_metric_values["Precision"][macro_name] = fmt_num(metrics["precision"])  # type: ignore[index]
            overall_metric_values["Recall"][macro_name] = fmt_num(metrics["recall"])  # type: ignore[index]
            overall_metric_values["Fone"][macro_name] = fmt_num(metrics["f1"])  # type: ignore[index]

    overall_winners = {
        metric: pick_winners(values)
        for metric, values in overall_metric_values.items()
    }

    lines.append("% --- RQ1: Overall performance ---")
    if best_macro_name is None or best_f1_value is None:
        lines.append(r"\newcommand{\BestModel}{XX}")
        lines.append(r"\newcommand{\BestModelx}{XX}")
        lines.append(r"\newcommand{\BestFone}{XX}")
        lines.append(r"\newcommand{\BestFonex}{XX}")
    else:
        best_model_value = MACRO_TO_TITLE.get(best_macro_name, best_macro_name)
        best_fone_value = fmt_num(best_f1_value)
        lines.append(f"\\newcommand{{\\BestModel}}{{{best_model_value}}}")
        lines.append(f"\\newcommand{{\\BestModelx}}{{{best_model_value}}}")
        lines.append(f"\\newcommand{{\\BestFone}}{{{best_fone_value}}}")
        lines.append(f"\\newcommand{{\\BestFonex}}{{{best_fone_value}}}")
    lines.append("")
    
    # Handle FD metrics
    fd_metrics = metrics_by_macro.get("FD")
    if fd_metrics is not None:
        fd_precision = fmt_num(fd_metrics["precision"])  # type: ignore[index]
        fd_recall = fmt_num(fd_metrics["recall"])  # type: ignore[index]
        fd_f1 = fmt_num(fd_metrics["f1"])  # type: ignore[index]
        lines.append(
            "\\newcommand{\\FDPrecision}{"
            + wrap_bold_if_needed(fd_precision, overall_winners["Precision"].get("FD", False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDPrecisionx}{"
            + fd_precision
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDRecall}{"
            + wrap_bold_if_needed(fd_recall, overall_winners["Recall"].get("FD", False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDRecallx}{"
            + fd_recall
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDFone}{"
            + wrap_bold_if_needed(fd_f1, overall_winners["Fone"].get("FD", False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDFonex}{"
            + fd_f1
            + "}"
        )
    else:
        lines.append("\\newcommand{\\FDPrecision}{XX}")
        lines.append("\\newcommand{\\FDPrecisionx}{XX}")
        lines.append("\\newcommand{\\FDRecall}{XX}")
        lines.append("\\newcommand{\\FDRecallx}{XX}")
        lines.append("\\newcommand{\\FDFone}{XX}")
        lines.append("\\newcommand{\\FDFonex}{XX}")
    lines.append("")

    for macro_name in ["GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
        p_val = overall_metric_values["Precision"][macro_name]
        r_val = overall_metric_values["Recall"][macro_name]
        f_val = overall_metric_values["Fone"][macro_name]

        lines.append(
            "\\newcommand{\\" + macro_name + "Precision}{"
            + wrap_bold_if_needed(p_val, overall_winners["Precision"].get(macro_name, False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\" + macro_name + "Precisionx}{"
            + p_val
            + "}"
        )
        lines.append(
            "\\newcommand{\\" + macro_name + "Recall}{"
            + wrap_bold_if_needed(r_val, overall_winners["Recall"].get(macro_name, False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\" + macro_name + "Recallx}{"
            + r_val
            + "}"
        )
        lines.append(
            "\\newcommand{\\" + macro_name + "Fone}{"
            + wrap_bold_if_needed(f_val, overall_winners["Fone"].get(macro_name, False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\" + macro_name + "Fonex}{"
            + f_val
            + "}"
        )
        lines.append("")

    lines.append("% --- RQ2: Category-wise F1 - FlowDroid ---")

    # Winners per category row considering all models.
    category_row_winners: Dict[str, Dict[str, bool]] = {}
    for category, suffix in CATEGORY_TO_SUFFIX.items():
        values_for_row = {}
        
        # FD metrics
        fd_metrics = metrics_by_macro.get("FD")
        if fd_metrics is not None:
            category_f1 = fd_metrics["category_f1"]  # type: ignore[index]
            score = category_f1.get(category)  # type: ignore[union-attr]
            values_for_row["FD"] = "XX" if score is None else fmt_num(score)
        else:
            values_for_row["FD"] = "XX"
        
        for macro_name in ["GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
            metrics = metrics_by_macro.get(macro_name)
            if metrics is None:
                values_for_row[macro_name] = "XX"
                continue
            category_f1 = metrics["category_f1"]  # type: ignore[index]
            score = category_f1.get(category)  # type: ignore[union-attr]
            values_for_row[macro_name] = "XX" if score is None else fmt_num(score)
        category_row_winners[suffix] = pick_winners(values_for_row)

    for suffix in [
        "Aliasing",
        "AndroidSpecific",
        "ArraysAndLists",
        "Callbacks",
        "DynamicLoading",
        "EmulatorDetection",
        "FieldAndObject",
        "GeneralJava",
        "ImplicitFlows",
        "ICC",
        "Lifecycle",
        "Native",
        "Reflection",
        "ReflectionCC",
        "SelfModification",
        "Threading",
    ]:
        fd_val = category_row_winners[suffix].get("FD", "XX")
        # Retrieve the actual FD value from metrics if available
        fd_metrics = metrics_by_macro.get("FD")
        if fd_metrics is not None:
            category_f1 = fd_metrics["category_f1"]  # type: ignore[index]
            # Find the key that maps to this suffix (reverse lookup from CATEGORY_TO_SUFFIX)
            category_key = None
            for cat_key, cat_suffix in CATEGORY_TO_SUFFIX.items():
                if cat_suffix == suffix:
                    category_key = cat_key
                    break
            if category_key:
                score = category_f1.get(category_key)  # type: ignore[union-attr]
                fd_val = "XX" if score is None else fmt_num(score)
        
        lines.append(
            "\\newcommand{\\FDFone" + suffix + "}{"
            + wrap_bold_if_needed(fd_val, category_row_winners[suffix].get("FD", False))
            + "}"
        )
        lines.append(
            "\\newcommand{\\FDFone" + suffix + "x}{"
            + fd_val
            + "}"
        )
    lines.append("")

    for macro_name in ["GeminiFlash", "GeminiPro", "GLM", "Qwen"]:
        lines.append(f"% --- RQ2: Category-wise F1 - {MACRO_TO_TITLE[macro_name]} ---")
        metrics = metrics_by_macro.get(macro_name)
        category_f1 = None if metrics is None else metrics["category_f1"]

        for category, suffix in CATEGORY_TO_SUFFIX.items():
            if category_f1 is None:
                value = "XX"
            else:
                score = category_f1.get(category)  # type: ignore[union-attr]
                value = "XX" if score is None else fmt_num(score)

            lines.append(
                "\\newcommand{\\" + macro_name + "Fone" + suffix + "}{"
                + wrap_bold_if_needed(value, category_row_winners[suffix].get(macro_name, False))
                + "}"
            )
            lines.append(
                "\\newcommand{\\" + macro_name + "Fone" + suffix + "x}{"
                + value
                + "}"
            )
        lines.append("")

    macros_file.parent.mkdir(parents=True, exist_ok=True)
    macros_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Macro file scritto: {macros_file}")


def main() -> int:
    args = parse_args()

    script_dir = Path(__file__).resolve().parent
    root_dir = Path(args.root_dir).resolve() if args.root_dir else script_dir.parent

    raw_results_dir = (root_dir / args.raw_results_dir).resolve()
    data_dir = (root_dir / args.data_dir).resolve()
    parsed_results_dir = (root_dir / args.parsed_results_dir).resolve()
    corrected_dir = (root_dir / args.corrected_dir).resolve()
    macros_file = (root_dir / args.macros_file).resolve()

    if not raw_results_dir.is_dir():
        print(f"Errore: cartella non trovata: {raw_results_dir}", file=sys.stderr)
        return 1

    data_dir.mkdir(parents=True, exist_ok=True)

    print("==> Generazione majority JSON per ogni cartella results_*")
    for results_path in sorted(raw_results_dir.glob("results_*")):
        if not results_path.is_dir():
            continue

        results_folder = results_path.name
        model_key = results_folder[len("results_") :]
        if not model_key:
            print(f"[SKIP] Nome cartella non conforme: {results_folder}")
            continue

        model_folders_json = json.dumps({model_key: "."}, ensure_ascii=False)

        print(f"[RUN] {results_folder} -> model key: {model_key}")
        run_cmd(
            [
                sys.executable,
                str(root_dir / "scripts" / "generate_majority_jsons.py"),
                "--data-path",
                str(results_path),
                "--model-folders",
                model_folders_json,
                "--output-dir",
                str(data_dir),
            ],
            cwd=root_dir,
        )

    print("==> Check contro ground truth per ogni cartella in generated/merged_results")
    for data_model_dir in sorted(data_dir.glob("*")):
        if not data_model_dir.is_dir():
            continue
        print(f"[CHECK] {data_model_dir.name}")
        run_cmd(
            [
                sys.executable,
                str(root_dir / "scripts" / "check_results_against_ground_truth.py"),
                "--data-dir",
                str(data_model_dir),
                "--relaxed"
            ],
            cwd=root_dir,
        )

    print("==> Generazione macro LaTeX da parsed_results")
    generate_macros(corrected_dir=corrected_dir, parsed_results_dir=parsed_results_dir, macros_file=macros_file)

    print("==> Completato")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
