#!/bin/bash
# Paper reruns, one after another: fixed boards, then two repeat runs on the buggy boards of a 20-case subset.
# Uses the owner's main Claude Code login (same HOME his `claude` shell function sets). Flat plan only.
cd "$(dirname "$0")"
PY=/home/phyrexian/Downloads/llm_automation/project_portfolio/Hardware-Splicer/.venv/bin/python
export PAPER_CLAUDE_HOME=/home/phyrexian/.claude-home/main PAPER_GAP_SECONDS=20
run() { ionice -c3 nice -n 19 $PY -I rerun_heldout3.py "$@" || exit $?; }
run fixed --tag fixed-20261213b
run repeat --tag repeat1-20261213 --subset repeat_subset.json --sides before
run repeat --tag repeat2-20261213 --subset repeat_subset.json --sides before
echo "$(date '+%F %T') queue done" >> queue.log
