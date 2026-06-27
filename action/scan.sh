#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "${ACTION_PATH}/../backend" && pwd)"
export PYTHONPATH="${BACKEND_DIR}"
SCAN_DIR="${GITHUB_WORKSPACE}/${INPUT_PATH:-.}"
RESULT_DIR="${RUNNER_TEMP:-/tmp}/intellicode"
mkdir -p "${RESULT_DIR}"

CHANGED_FILES=()
INCREMENTAL="false"
BASE_REF="origin/${INPUT_BASE_REF}"

if [ "${GITHUB_EVENT_NAME}" = "pull_request" ]; then
  mapfile -t CHANGED_FILES < <(
    python "${ACTION_PATH}/list_changed_files.py" "${SCAN_DIR}" "${BASE_REF}" 2>/dev/null || true
  )
  if [ ${#CHANGED_FILES[@]} -gt 0 ]; then
    INCREMENTAL="true"
  fi
fi

scan_to_json() {
  local target="$1"
  local outfile="$2"
  shift 2
  cd "${BACKEND_DIR}"
  if [ "$#" -gt 0 ]; then
    python -m app.cli scan "${target}" --files "$@" --format json -o "${outfile}" || true
  else
    python -m app.cli scan "${target}" --format json -o "${outfile}" || true
  fi
}

scan_to_sarif() {
  local target="$1"
  local outfile="$2"
  shift 2
  cd "${BACKEND_DIR}"
  if [ "$#" -gt 0 ]; then
    python -m app.cli scan "${target}" --files "$@" --format sarif -o "${outfile}" || true
  else
    python -m app.cli scan "${target}" --format sarif -o "${outfile}" || true
  fi
}

# PR head scan (changed files only when incremental)
if [ "${INCREMENTAL}" = "true" ]; then
  scan_to_json "${SCAN_DIR}" "${RESULT_DIR}/current.json" "${CHANGED_FILES[@]}"
  scan_to_sarif "${SCAN_DIR}" "${RESULT_DIR}/results.sarif" "${CHANGED_FILES[@]}"
else
  scan_to_json "${SCAN_DIR}" "${RESULT_DIR}/current.json"
  scan_to_sarif "${SCAN_DIR}" "${RESULT_DIR}/results.sarif"
fi

CURRENT_SCORE=$(python -c "import json; d=json.load(open('${RESULT_DIR}/current.json')); print(d.get('aggregate_health_score', 0))")
CURRENT_ISSUES=$(python -c "import json; d=json.load(open('${RESULT_DIR}/current.json')); print(d.get('total_issues', 0))")
CURRENT_FILES=$(python -c "import json; d=json.load(open('${RESULT_DIR}/current.json')); print(d.get('total_files_analyzed', 0))")

BASE_SCORE=""
BASE_ISSUES=""
DELTA=""
BASE_JSON="${RESULT_DIR}/base.json"
DELTA_JSON="${RESULT_DIR}/delta.json"

if [ "${GITHUB_EVENT_NAME}" = "pull_request" ]; then
  WORKTREE="${RESULT_DIR}/base-worktree"
  git worktree add --detach "${WORKTREE}" "${BASE_REF}" 2>/dev/null || \
    git worktree add --detach "${WORKTREE}" "${INPUT_BASE_REF}" 2>/dev/null || true

  if [ -d "${WORKTREE}" ]; then
    BASE_SCAN_DIR="${WORKTREE}/${INPUT_PATH:-.}"
    if [ "${INCREMENTAL}" = "true" ]; then
      scan_to_json "${BASE_SCAN_DIR}" "${BASE_JSON}" "${CHANGED_FILES[@]}"
    else
      scan_to_json "${BASE_SCAN_DIR}" "${BASE_JSON}"
    fi

    if [ -f "${BASE_JSON}" ]; then
      BASE_SCORE=$(python -c "import json; d=json.load(open('${BASE_JSON}')); print(d.get('aggregate_health_score', 0))")
      BASE_ISSUES=$(python -c "import json; d=json.load(open('${BASE_JSON}')); print(d.get('total_issues', 0))")
      DELTA=$(python -c "c=float('${CURRENT_SCORE}'); b=float('${BASE_SCORE}'); d=round(c-b); print(f'+{d}' if d>0 else str(d))")
      python -m app.cli compare "${RESULT_DIR}/current.json" "${BASE_JSON}" --format json -o "${DELTA_JSON}" >/dev/null 2>&1 || true
    fi

    git worktree remove --force "${WORKTREE}" 2>/dev/null || true
  fi
fi

echo "health-score=${CURRENT_SCORE}" >> "${GITHUB_OUTPUT}"
echo "total-issues=${CURRENT_ISSUES}" >> "${GITHUB_OUTPUT}"
echo "sarif-path=${RESULT_DIR}/results.sarif" >> "${GITHUB_OUTPUT}"
echo "incremental=${INCREMENTAL}" >> "${GITHUB_OUTPUT}"
echo "changed-files=${#CHANGED_FILES[@]}" >> "${GITHUB_OUTPUT}"
[ -n "${DELTA}" ] && echo "health-delta=${DELTA}" >> "${GITHUB_OUTPUT}"

# Fail threshold
if [ -n "${INPUT_FAIL_UNDER}" ]; then
  python -c "
import sys
score = float('${CURRENT_SCORE}')
threshold = float('${INPUT_FAIL_UNDER}')
sys.exit(1 if score < threshold else 0)
"
fi

# PR comment
if [ "${INPUT_POST_COMMENT}" = "true" ] && [ "${GITHUB_EVENT_NAME}" = "pull_request" ] && [ -n "${DELTA}" ]; then
  export RESULT_DIR CURRENT_SCORE BASE_SCORE BASE_ISSUES DELTA CURRENT_ISSUES CURRENT_FILES INPUT_BASE_REF INPUT_TOKEN INCREMENTAL
  python "${ACTION_PATH}/post_comment.py"
fi
