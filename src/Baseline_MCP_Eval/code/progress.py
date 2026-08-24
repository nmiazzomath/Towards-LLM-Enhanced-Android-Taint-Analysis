#!/usr/bin/env python3
"""Live progress monitor for start.sh experiments.

Usage:
    python3 progress.py <model_safe_name> [--num-runs N] [--interval S]
                        [--standalone A,B,...] [--template C,D,...]

Examples:
    python3 progress.py gemini-3-flash-preview --num-runs 3
    python3 progress.py gpt-oss_20b --num-runs 3 --interval 10
"""

import argparse
import sys
import time
from pathlib import Path

try:
    from tqdm import tqdm
except ImportError:
    print("tqdm not found. Install with: pip install tqdm", file=sys.stderr)
    sys.exit(1)

SCRIPT_DIR = Path(__file__).parent
APK_DIR = SCRIPT_DIR / "apk"

DEFAULT_STANDALONE = ["A"]
DEFAULT_TEMPLATE: list[str] = []
DEFAULT_NUM_RUNS = 1
DEFAULT_INTERVAL = 5  # seconds


def find_apks() -> list[Path]:
    return sorted(APK_DIR.rglob("*.apk"))


def output_exists(out_dir: Path, basename: str) -> bool:
    p = out_dir / basename
    if p.exists() and p.stat().st_size > 0:
        return True
    for f in out_dir.rglob(basename):
        if f.stat().st_size > 0:
            return True
    return False


def apk_out_dir(results_dir: Path, apk: Path) -> Path:
    rel = apk.relative_to(APK_DIR)
    parts = rel.parts
    apk_name = parts[-1].removesuffix(".apk")
    if len(parts) > 1:
        return results_dir.joinpath(*parts[:-1]) / apk_name
    return results_dir / apk_name


def count_done(
    results_dir: Path,
    apks: list[Path],
    num_runs: int,
    standalone_prompts: list[str],
    template_prompts: list[str],
) -> int:
    done = 0
    for apk in apks:
        out_dir = apk_out_dir(results_dir, apk)
        for prompt_idx in standalone_prompts:
            for run in range(num_runs):
                if output_exists(out_dir, f"prompt{prompt_idx}_run{run}.json"):
                    done += 1
        for prompt_idx in template_prompts:
            if out_dir.exists():
                for run in range(num_runs):
                    matches = list(out_dir.rglob(f"prompt{prompt_idx}_pair*_run{run}.json"))
                    done += sum(1 for f in matches if f.stat().st_size > 0)
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Live progress monitor for start.sh.")
    parser.add_argument("model", help="Model safe name (e.g. gemini-3-flash-preview)")
    parser.add_argument("--num-runs", type=int, default=DEFAULT_NUM_RUNS,
                        help=f"Total runs per APK (default: {DEFAULT_NUM_RUNS})")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL,
                        help=f"Refresh interval in seconds (default: {DEFAULT_INTERVAL})")
    parser.add_argument("--standalone", default=",".join(DEFAULT_STANDALONE),
                        help="Comma-separated standalone prompt indices (default: A)")
    parser.add_argument("--template", default="",
                        help="Comma-separated template prompt indices (default: none)")
    args = parser.parse_args()

    standalone = [s.strip() for s in args.standalone.split(",") if s.strip()]
    template = [s.strip() for s in args.template.split(",") if s.strip()] if args.template else []

    results_dir = SCRIPT_DIR.parent / f"results_{args.model}"
    apks = find_apks()
    num_apks = len(apks)
    runs_per_apk = len(standalone) * args.num_runs  # template pairs not pre-known
    total = num_apks * runs_per_apk

    print(f"Model     : results_{args.model}")
    print(f"APKs      : {num_apks}")
    print(f"Runs/APK  : {args.num_runs}  (standalone: {standalone})")
    print(f"Total     : {total}")
    print(f"Interval  : {args.interval}s  (Ctrl+C to stop)\n")

    bar = tqdm(total=total, unit="run")

    last_done = 0
    try:
        while True:
            done = count_done(results_dir, apks, args.num_runs, standalone, template)
            delta = done - last_done
            missing = total - done

            # update bar by the delta since last check
            if done != last_done:
                bar.update(done - last_done)
                last_done = done

            bar.set_postfix(done=done, missing=missing, new=f"+{delta}")
            bar.refresh()

            if missing <= 0:
                bar.close()
                print("\nAll runs complete!")
                break

            time.sleep(args.interval)

    except KeyboardInterrupt:
        bar.close()
        print(f"\nStopped. {last_done}/{total} done, {total - last_done} remaining.")


if __name__ == "__main__":
    main()
