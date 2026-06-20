#!/usr/bin/env bash
# Daily cron entrypoint for the hospital pricing agent.
# Runs Claude Code with the orchestration playbook from CLAUDE.md.
#
# Usage:
#   ./run_daily.sh               # normal run
#   ./run_daily.sh --dry-run     # select target only, don't advance rotation
#
# Cron example (9am CT daily):
#   0 9 * * * cd /Users/mattfinch/Desktop/hpt-triage/pricing-agent && ./run_daily.sh >> logs/run.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

DATE=$(date +%Y-%m-%d)
LOG_DIR="$SCRIPT_DIR/logs"
OUTPUT_DIR="$SCRIPT_DIR/output"
mkdir -p "$LOG_DIR" "$OUTPUT_DIR"

LOG_FILE="$LOG_DIR/run_${DATE}.log"

echo "=== HPT Pricing Agent — $DATE ===" | tee -a "$LOG_FILE"
echo "Started: $(date)" | tee -a "$LOG_FILE"

if [[ "${1:-}" == "--dry-run" ]]; then
  echo "[dry-run] Selecting target only — rotation state will not advance." | tee -a "$LOG_FILE"
  python skills/select-target/select_target.py --dry-run 2>&1 | tee -a "$LOG_FILE"
  exit 0
fi

# Run the full analysis via Claude Code
claude --print \
  --model claude-opus-4-7 \
  "Run today's hospital pricing analysis following the orchestration steps in CLAUDE.md. \
Today's date is $DATE. \
Save the merged JSON to output/merged_\${metro}_\${drg}_${DATE}.json and the final output \
to output/daily_\${metro}_\${drg}_${DATE}.json. \
Print the tweet and table to stdout when done." \
  2>&1 | tee -a "$LOG_FILE"

echo "Finished: $(date)" | tee -a "$LOG_FILE"
