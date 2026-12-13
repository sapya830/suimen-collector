#!/usr/bin/env python3
"""PreToolUse フック: 絶対ルールを決定論的に守らせる（標準ライブラリのみ）。

deny（止める）:
  - DB 本体（*.db / *.db-wal / *.db-shm）と archive/ 配下への Write/Edit
  - 封印済み文書（reports/prereg_*.md で既に存在し DRAFT を含まないもの、reports/seal_*.md）の Write/Edit
  - .env / 認証情報ファイルの Write/Edit
  - Bash の強制プッシュ、rm -rf、archive DB への書き込み接続
ask（ユーザー確認）:
  - モデル・paper・収集・本番骨組み（ml/models/, ml/paper_*.py, run_paper*.py, run_daily.sh,
    collector/scheduler.py, prod/）の Write/Edit
  - master への push、git reset --hard、SQL の DELETE/DROP/UPDATE を含む Bash
それ以外は何も出さずに通す。フック自体が落ちた場合は通す（fail-open）ため、permissions.deny と併用する。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def out(decision, reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def rel(path):
    p = path.replace("\\", "/")
    root = ROOT.replace("\\", "/")
    # worktree 内でも本体でも、リポジトリ相対に直す
    m = re.search(r"/suimen-collector/(?:\.claude/worktrees/[^/]+/)?(.*)$", p)
    if m:
        return m.group(1)
    if p.lower().startswith(root.lower() + "/"):
        return p[len(root) + 1:]
    return p


def check_file(tool_input):
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not path:
        return
    r = rel(path)
    low = r.lower()
    name = os.path.basename(low)
    if re.search(r"\.db(-wal|-shm)?$", low) or low.startswith("archive/"):
        out("deny", f"DB・アーカイブは直接編集しない（{r}）。派生データは archive/features_*.db 等へスクリプトで出す。")
    if re.match(r"reports/seal_.*\.md$", low):
        out("deny", f"封印記録は変更しない（{r}）。")
    if re.match(r"reports/prereg_.*\.md$", low) and "draft" not in name and os.path.exists(path):
        out("deny", f"封印済みの事前登録は変更しない（{r}）。修正は新しい版の DRAFT を作って承認を得る。")
    if name in (".env",) or name.startswith(".env.") or name in (".credentials.json",):
        out("deny", f"秘密情報ファイルは編集しない（{r}）。")
    if (low.startswith("ml/models/") or re.match(r"ml/paper_.*\.py$", low) or re.match(r"run_paper.*\.py$", low)
            or low in ("run_daily.sh", "collector/scheduler.py") or low.startswith("prod/")):
        out("ask", f"モデル・paper・収集・本番骨組みの変更です（{r}）。承認済みの変更か確認してください。")


def check_bash(tool_input):
    cmd = tool_input.get("command") or ""
    if re.search(r"git\s+push\b.*(--force\b|--force-with-lease\b|\s-f\b|\s\+\S)", cmd):
        out("deny", "強制プッシュはしない。")
    if re.search(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r", cmd):
        out("deny", "rm -rf は使わない。消す対象を個別に確認してから削除する。")
    if re.search(r"pckyotei_2011_2025\.db", cmd) and not re.search(r"mode=ro", cmd) and re.search(
            r"(sqlite3\s|INSERT|UPDATE|DELETE|DROP|ALTER|VACUUM|\bcp\b.*pckyotei|\bmv\b)", cmd, re.I):
        out("deny", "アーカイブ DB は読み取り専用（mode=ro）でのみ開く。")
    if re.search(r"git\s+push\b.*\b(master|main)\b", cmd):
        out("ask", "master への push はユーザー承認が必要。")
    if re.search(r"git\s+reset\s+--hard", cmd):
        out("ask", "git reset --hard は未コミットの作業を消す。")
    if re.search(r"\b(DELETE\s+FROM|DROP\s+(TABLE|INDEX|VIEW)|UPDATE\s+\w+\s+SET)\b", cmd, re.I):
        out("ask", "DB を書き換える SQL を含む。対象 DB と件数を確認してから実行する。")


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        check_file(ti)
    elif tool in ("Bash", "PowerShell"):
        check_bash(ti)
    sys.exit(0)


if __name__ == "__main__":
    main()
