#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
RID=$(./.venv/bin/python3 -c "import sqlite3;c=sqlite3.connect('file:suimen.db?mode=ro',uri=True);print(c.execute(\"select race_id from paper_decisions where status='ok' order by race_id desc limit 1\").fetchone()[0])")
echo RID=$RID > analysis/wf/test_paper_f.log
./.venv/bin/python3 run_paper.py --race-id $RID --dry-run >> analysis/wf/test_paper_f.log 2>&1
