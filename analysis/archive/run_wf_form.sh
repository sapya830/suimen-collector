#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector/.claude/worktrees/pensive-mestorf-2b19f4/analysis/archive
for s in 1 2; do /mnt/c/Users/saqya/suimen-collector/.venv/bin/python3 -u wf_form_long.py $s; done > ~/fb/form_out/wf_form_long.log 2>&1
echo FINISHED >> ~/fb/form_out/wf_form_long.log
