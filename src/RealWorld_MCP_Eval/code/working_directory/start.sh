#!/bin/bash
set -euo pipefail

###############################################################################
# start.sh <cmd> <model> [--no-ghidra]
#
# cmd   : gemini | codex
# model : model name passed to the CLI (sanitized for the results dir name)
#
# For each APK in apk/ (including subfolders):
#   1. Read its source-sink pairs from source_sink_pairs.json
#   2. Open jadx-gui for the APK (using a temp copy to mask the APK name)
#   3. For TEMPLATE prompts: run the model once per source-sink pair × NUM_RUNS
#      (replacing {SOURCE} and {SINK} placeholders in the prompt)
#   4. For STANDALONE prompts: run the model NUM_RUNS times (no substitution)
#   5. Close jadx-gui before moving to the next APK
#
# Results are saved under results_<model>/ preserving the subfolder structure.
# E.g. apk/subdir/foo.apk → results_<model>/subdir/foo/
###############################################################################

# ── Configuration ────────────────────────────────────────────────────────────
export COPILOT_PROVIDER_BASE_URL="http://localhost:11434/v1/"
export GEMINI_API_KEY="[redacted]"
export ANTHROPIC_AUTH_TOKEN=ollama
export ANTHROPIC_API_KEY=""
export ANTHROPIC_BASE_URL=http://localhost:11434

TEMPLATE_PROMPTS=()
STANDALONE_PROMPTS=(A)
NUM_RUNS=5
MIN_DURATION=5

# ── Argument parsing ─────────────────────────────────────────────────────────

usage() { echo "Usage: $0 <gemini|copilot|claude> <model> [--ghidra] [--num <n>] [--one]" >&2; exit 1; }

[[ $# -lt 2 ]] && usage

CMD="$1"; shift
MODEL="$1"; shift

case "$CMD" in
  gemini|copilot|claude) ;;
  *) echo "ERROR: cmd must be 'gemini', 'copilot', or 'claude', got: $CMD" >&2; usage ;;
esac

USE_GHIDRA=false
ONE_APK=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ghidra) USE_GHIDRA=true; shift ;;
    --one) ONE_APK=true; shift ;;
    --num)
      [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || { echo "ERROR: --num requires a positive integer" >&2; usage; }
      NUM_RUNS="$2"; shift 2 ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage ;;
  esac
done

# ── Internal settings ────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PARENT_DIR="$(dirname "$SCRIPT_DIR")"
WDIR="${SCRIPT_DIR}"
PAIRS_FILE="${PARENT_DIR}/prompt/source_sink_pairs.json"
APK_DIR="${PARENT_DIR}/apk"
EXTRACT_JSON="${SCRIPT_DIR}/extract_json.py"

# Sanitize model name: replace any char that is not alphanumeric, dash, or dot
MODEL_SAFE="${MODEL//[^a-zA-Z0-9.\-]/_}"
RESULTS_DIR="$(dirname "${PARENT_DIR}")/results_${MODEL_SAFE}"

# ── Helpers ──────────────────────────────────────────────────────────────────

die() { echo "ERROR: $*" >&2; exit 1; }

command -v jq       >/dev/null 2>&1 || die "jq is required but not installed."
command -v jadx-gui >/dev/null 2>&1 || die "jadx-gui is required but not installed."
command -v python3  >/dev/null 2>&1 || die "python3 is required but not installed."
[[ -f "$PAIRS_FILE" ]] || die "Source-sink pairs file not found: $PAIRS_FILE"
[[ -f "$EXTRACT_JSON" ]] || die "extract_json.py not found at: $EXTRACT_JSON"

case "$CMD" in
  gemini)  command -v gemini  >/dev/null 2>&1 || die "gemini CLI is required but not installed." ;;
  copilot) command -v copilot >/dev/null 2>&1 || die "copilot CLI is required but not installed." ;;
  claude)  command -v claude  >/dev/null 2>&1 || die "claude CLI is required but not installed." ;;
esac

# run_model PROMPT_TEXT OUTPUT_FILE APK_HASH FAILS_FILE
run_model() {
  local prompt_text="$1"
  local output_file="$2"
  local apk_hash="$3"
  local fails_file="$4"

  echo "    ========================================================"
  echo "$prompt_text"
  echo "    ========================================================"

  local attempt=0
  local total_ms=0
  while true; do
    (( attempt++ )) || true
    local start_ms
    start_ms=$(date +%s%3N)

    ( cd "$WDIR"
      case "$CMD" in
        gemini)
          gemini --model "$MODEL" \
            --prompt "$prompt_text" \
            < /dev/null \
            > "$output_file"
          ;;
        copilot)
          copilot --allow-all-tools -s --reasoning-effort medium \
            --prompt "$prompt_text" \
            --model "$MODEL" \
            > "$output_file"
          ;;
        claude)
          claude --model "$MODEL" --tools "" --permission-mode "bypassPermissions" \
            -p "$prompt_text" \
            < /dev/null \
            > "$output_file" || true
          ;;
      esac
    )

    local end_ms
    end_ms=$(date +%s%3N)
    local elapsed_ms=$(( end_ms - start_ms ))
    local elapsed_s=$(( elapsed_ms / 1000 ))
    local elapsed_dec
    elapsed_dec=$(awk "BEGIN {printf \"%.2f\", $elapsed_ms / 1000}")
    (( total_ms += elapsed_ms )) || true
    local total_dec
    total_dec=$(awk "BEGIN {printf \"%.2f\", $total_ms / 1000}")

    if (( elapsed_s < MIN_DURATION )); then
      local fail_json
      fail_json=$(python3 "$EXTRACT_JSON" < "$output_file" || true)
      if [[ -n "$fail_json" ]] && printf '%s' "$fail_json" | jq empty 2>/dev/null; then
        local fail_entry
        fail_entry=$(printf '%s' "$fail_json" | jq \
          --argjson t "$elapsed_dec" --argjson a "$attempt" --arg h "$apk_hash" \
          'if type == "array" then {apk_sha256: $h, execution_time_seconds: $t, attempt: $a, results: .} else . + {apk_sha256: $h, execution_time_seconds: $t, attempt: $a} end')
        if [[ -f "$fails_file" ]]; then
          jq --argjson e "$fail_entry" '. += [$e]' "$fails_file" > "${fails_file}.tmp" && mv "${fails_file}.tmp" "$fails_file"
        else
          printf '[%s]\n' "$fail_entry" > "$fails_file"
        fi
      fi
    fi

    if (( elapsed_s >= MIN_DURATION )) || (( attempt >= 5 )); then
      local json_content
      json_content=$(python3 "$EXTRACT_JSON" < "$output_file" || true)
      local tmp_file="${output_file}.tmp"
      if [[ -n "$json_content" ]] && printf '%s' "$json_content" | \
          jq --argjson t "$elapsed_dec" --argjson T "$total_dec" --argjson a "$attempt" --arg h "$apk_hash" \
            'if type == "array" then {apk_sha256: $h, execution_time_seconds: $t, total_time_seconds: $T, attempt_count: $a, results: .} else . + {apk_sha256: $h, execution_time_seconds: $t, total_time_seconds: $T, attempt_count: $a} end' \
            > "$tmp_file" 2>/dev/null; then
        mv "$tmp_file" "$output_file"
        echo "    ✓ completed in ${elapsed_dec}s (total ${total_dec}s, attempt ${attempt}) → ${output_file}"
        break
      else
        rm -f "$tmp_file"
        sleep 1
        echo "    ⚠ could not extract valid JSON from output, retrying... (attempt ${attempt})"
      fi
    else
      echo "    ⚠ run finished in ${elapsed_dec}s (< ${MIN_DURATION}s), retrying... (attempt ${attempt})"
    fi
  done
}

output_exists() {
  local out_dir="$1"
  local basename="$2"
  [[ -s "${out_dir}/${basename}" ]] || \
    [[ -n "$(find "$out_dir" -mindepth 2 -name "$basename" -size +0c -print -quit 2>/dev/null)" ]]
}

# ── Main loop ────────────────────────────────────────────────────────────────

mkdir -p "$RESULTS_DIR"

while IFS= read -r -d '' APK; do
  [[ -f "$APK" ]] || continue

  APK_BASENAME="$(basename "$APK")"
  APK_NAME="${APK_BASENAME%.apk}"

  APK_PARENT="$(dirname "$APK")"
  REL_DIR="${APK_PARENT#"${APK_DIR}"}"
  REL_DIR="${REL_DIR#/}"

  if [[ -n "$REL_DIR" ]]; then
    OUT_DIR="${RESULTS_DIR}/${REL_DIR}/${APK_NAME}"
  else
    OUT_DIR="${RESULTS_DIR}/${APK_NAME}"
  fi

  echo "============================================================"
  echo "Processing: ${APK_BASENAME}"
  echo "Output dir: ${OUT_DIR}"
  echo "============================================================"

  if [[ ${#TEMPLATE_PROMPTS[@]} -gt 0 ]]; then
    PAIR_COUNT=$(jq -r --arg k "$APK_BASENAME" '.[$k] | length' "$PAIRS_FILE")
    if [[ "$PAIR_COUNT" == "null" || "$PAIR_COUNT" -eq 0 ]]; then
      echo "  ⚠ No source-sink pairs found for ${APK_BASENAME}, skipping."
      continue
    fi
    echo "  Found ${PAIR_COUNT} source-sink pair(s)."
  fi

  all_done=true

  if [[ ${#TEMPLATE_PROMPTS[@]} -gt 0 ]]; then
    _PAIR_COUNT=$(jq -r --arg k "$APK_BASENAME" '.[$k] | length' "$PAIRS_FILE")
    if [[ "$_PAIR_COUNT" != "null" && "$_PAIR_COUNT" -gt 0 ]]; then
      for prompt_idx in "${TEMPLATE_PROMPTS[@]}"; do
        for (( pair=0; pair<_PAIR_COUNT; pair++ )); do
          for (( run=0; run<NUM_RUNS; run++ )); do
            OUT_NAME="prompt${prompt_idx}_pair${pair}_run${run}.json"
            if ! output_exists "$OUT_DIR" "$OUT_NAME"; then
              all_done=false
              break 3
            fi
          done
        done
      done
    fi
  fi

  if $all_done; then
    for prompt_idx in "${STANDALONE_PROMPTS[@]}"; do
      for (( run=0; run<NUM_RUNS; run++ )); do
        OUT_NAME="prompt${prompt_idx}_run${run}.json"
        if ! output_exists "$OUT_DIR" "$OUT_NAME"; then
          all_done=false
          break 2
        fi
      done
    done
  fi

  if $all_done; then
    echo "  ✓ All results already exist for ${APK_BASENAME} — skipping entirely."
    echo ""
    continue
  fi

  TMP_DIR="${PARENT_DIR}/tmp"
  if [[ -d "$TMP_DIR" ]]; then
    echo "  Deleting tmp folder..."
    rm -rf "$TMP_DIR"
  fi

  echo "  Extracting .so files from APK..."
  mkdir -p "$TMP_DIR"
  unzip -j "$APK" '*.so' -d "$TMP_DIR" < /dev/null || true

  SO_FILES=()
  while IFS= read -r -d '' sofile; do
    SO_FILES+=("$sofile")
  done < <(find "$TMP_DIR" -maxdepth 1 -name '*.so' -print0)

  if ! $USE_GHIDRA && [[ ${#SO_FILES[@]} -gt 0 ]]; then
    echo "  ⚠ Found ${#SO_FILES[@]} .so file(s) but --ghidra is not enabled — skipping ${APK_BASENAME}."
    rm -rf "$TMP_DIR"
    echo ""
    continue
  fi

  GHIDRA_ACTIVE=false
  if $USE_GHIDRA && [[ ${#SO_FILES[@]} -gt 0 ]]; then
    GHIDRA_ACTIVE=true
  fi

  mkdir -p "$OUT_DIR"

  JADX_TMP_APK="${TMP_DIR}/analysis_target.apk"
  echo "  Copying APK to temp location for jadx-gui..."
  cp "$APK" "$JADX_TMP_APK"
  sleep 1

  ORIG_HASH=$(sha256sum "$APK" | cut -d' ' -f1)
  COPY_HASH=$(sha256sum "$JADX_TMP_APK" | cut -d' ' -f1)
  if [[ "$ORIG_HASH" != "$COPY_HASH" ]]; then
    die "Hash mismatch for ${APK_BASENAME}: original=${ORIG_HASH}, copy=${COPY_HASH}"
  fi
  echo "  APK sha256 verified: ${ORIG_HASH}"
  APK_HASH="$ORIG_HASH"

  echo "  Killing any leftover jadx-gui processes..."
  kill $(ps aux | grep "jadx" | grep -v grep | awk '{print $2}') 2>/dev/null || true
  sleep 1

  echo "  Starting jadx-gui..."
  jadx-gui "$JADX_TMP_APK" < /dev/null &
  JADX_PID=$!

  GHIDRA_PID=""
  if $USE_GHIDRA && [[ ${#SO_FILES[@]} -gt 0 ]]; then
    echo "  Found ${#SO_FILES[@]} .so file(s), starting Ghidra..."
    GHIDRA_CMD=("${PARENT_DIR}/ghidra-cli.sh" -n)
    for sofile in "${SO_FILES[@]}"; do
      GHIDRA_CMD+=( -i "$sofile" )
    done
    "${GHIDRA_CMD[@]}" < /dev/null &
    GHIDRA_PID=$!
    echo "  Confirm opening ghidra..."
    sleep 10
  else
    echo "  No .so files found — skipping Ghidra."
  fi
  echo "  Waiting 10 seconds for tools to initialise..."
  sleep 10
  echo ""
  echo "============================================================="
  echo "======================  READY TO START ======================"
  echo "============================================================="
  echo ""

  for prompt_idx in "${TEMPLATE_PROMPTS[@]}"; do
    _PROMPT_FILE="${PARENT_DIR}/prompt/prompt${prompt_idx}.md"
    if ! $GHIDRA_ACTIVE && [[ -f "${PARENT_DIR}/prompt/prompt${prompt_idx}_no_ghidra.md" ]]; then
      _PROMPT_FILE="${PARENT_DIR}/prompt/prompt${prompt_idx}_no_ghidra.md"
    fi
    PROMPT_TEMPLATE="$(cat "$_PROMPT_FILE")"

    for (( pair=0; pair<PAIR_COUNT; pair++ )); do
      SOURCE=$(jq -r --arg k "$APK_BASENAME" --argjson i "$pair" '.[$k][$i].source' "$PAIRS_FILE")
      SINK=$(jq -r   --arg k "$APK_BASENAME" --argjson i "$pair" '.[$k][$i].sink'   "$PAIRS_FILE")

      PROMPT_FILLED="${PROMPT_TEMPLATE//\{SOURCE\}/$SOURCE}"
      PROMPT_FILLED="${PROMPT_FILLED//\{SINK\}/$SINK}"

      for (( run=0; run<NUM_RUNS; run++ )); do
        OUT_NAME="prompt${prompt_idx}_pair${pair}_run${run}.json"
        OUTPUT_FILE="${OUT_DIR}/${OUT_NAME}"
        if output_exists "$OUT_DIR" "$OUT_NAME"; then
          echo "  → prompt${prompt_idx} pair${pair} run${run} — already exists, skipping."
          continue
        fi
        echo "  → prompt${prompt_idx} pair${pair} run${run}  [source=${SOURCE}, sink=${SINK}]"
        run_model "$PROMPT_FILLED" "$OUTPUT_FILE" "$APK_HASH" "${OUT_DIR}/prompt${prompt_idx}_fails.json"
      done
    done
  done

  for prompt_idx in "${STANDALONE_PROMPTS[@]}"; do
    _PROMPT_FILE="${PARENT_DIR}/prompt/prompt${prompt_idx}.md"
    if ! $GHIDRA_ACTIVE && [[ -f "${PARENT_DIR}/prompt/prompt${prompt_idx}_no_ghidra.md" ]]; then
      _PROMPT_FILE="${PARENT_DIR}/prompt/prompt${prompt_idx}_no_ghidra.md"
    fi
    PROMPT_TEXT="$(cat "$_PROMPT_FILE")"

    for (( run=0; run<NUM_RUNS; run++ )); do
      OUT_NAME="prompt${prompt_idx}_run${run}.json"
      OUTPUT_FILE="${OUT_DIR}/${OUT_NAME}"
      if output_exists "$OUT_DIR" "$OUT_NAME"; then
        echo "  → prompt${prompt_idx} run${run} — already exists, skipping."
        continue
      fi
      echo "  → prompt${prompt_idx} run${run}"
      run_model "$PROMPT_TEXT" "$OUTPUT_FILE" "$APK_HASH" "${OUT_DIR}/prompt${prompt_idx}_fails.json"
    done
  done

  echo "  Stopping jadx-gui (PID ${JADX_PID})..."
  kill "$JADX_PID" 2>/dev/null && wait "$JADX_PID" 2>/dev/null || true
  echo "  Waiting 3 seconds for jadx-gui to close..."
  sleep 3
  echo "  jadx-gui stopped."

  if [[ -n "$GHIDRA_PID" ]]; then
    echo "  Stopping ghidra (PID ${GHIDRA_PID})..."
    kill "$GHIDRA_PID" 2>/dev/null && wait "$GHIDRA_PID" 2>/dev/null || true
    echo "  Waiting 5 seconds for ghidra to close..."
    sleep 5
    echo "  ghidra stopped."
  fi
  echo ""

  if $ONE_APK; then
    echo "  --one flag provided. Stopping after one analyzed APK."
    for i in {1..4}; do
      echo -en "\007"
      sleep 1
    done
    break
  fi

done < <(find "$APK_DIR" -name '*.apk' -print0)

echo "All done."
