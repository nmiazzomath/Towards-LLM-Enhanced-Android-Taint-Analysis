#!/usr/bin/env python3
"""Compute classification metrics from a CSV containing tp/tn/fp/fn columns."""

import argparse
import csv
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read a CSV with tp/tn/fp/fn columns and compute overall accuracy, "
            "precision, recall, and F1 score."
        )
    )
    parser.add_argument("csv_file", help="Path to the input CSV file")
    return parser.parse_args()


def safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def to_int(value: str) -> int:
    value = (value or "").strip()
    if value == "":
        return 0
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Cannot parse integer value: {value!r}") from exc


def main() -> None:
    args = parse_args()
    csv_path = Path(args.csv_file)

    if not csv_path.is_file():
        raise SystemExit(f"Error: file not found: {csv_path}")

    tp = tn = fp = fn = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"tp", "tn", "fp", "fn"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            missing_str = ", ".join(sorted(missing))
            raise SystemExit(f"Error: missing required column(s): {missing_str}")

        for row in reader:
            tp += to_int(row.get("tp", "0"))
            tn += to_int(row.get("tn", "0"))
            fp += to_int(row.get("fp", "0"))
            fn += to_int(row.get("fn", "0"))

    total = tp + tn + fp + fn

    accuracy = safe_div(tp + tn, total)
    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2 * precision * recall, precision + recall)

    print(f"File: {csv_path}")
    print(f"TP={tp} TN={tn} FP={fp} FN={fn} TOTAL={total}")
    print(f"Accuracy : {accuracy:.6f} ({accuracy * 100:.2f}%)")
    print(f"Precision: {precision:.6f} ({precision * 100:.2f}%)")
    print(f"Recall   : {recall:.6f} ({recall * 100:.2f}%)")
    print(f"F1 score : {f1:.6f} ({f1 * 100:.2f}%)")


if __name__ == "__main__":
    main()
