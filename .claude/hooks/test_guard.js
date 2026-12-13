#!/usr/bin/env node
// guard.js の回帰テスト（読み取りのみ。guard に疑似入力を渡して終了コードを見るだけ）
// 使い方: node .claude/hooks/test_guard.js   → 最終行 "N/N ok"、NG があれば exit 1
'use strict';
const path = require('path');
const { spawnSync } = require('child_process');

const proj = path.resolve(__dirname, '..', '..');
const guard = path.join(__dirname, 'guard.js');
const MAIN = 'C:/Users/saqya/suimen-collector';

const cases = [
  // [tool, input, 期待する終了コード（2=止める, 0=通す）]
  ['Write', { file_path: 'archive/x.txt' }, 2],
  ['Edit', { file_path: `${MAIN}/archive/pckyotei_2011_2025.db` }, 2],
  ['Write', { file_path: 'data/manshu.db' }, 2],
  ['Write', { file_path: 'alert_config.json' }, 2],
  ['Edit', { file_path: 'reports/prereg_tmq150_2026-12-12.md' }, 2],
  ['Edit', { file_path: `${MAIN}/reports/prereg_tmq150_2026-12-12.md` }, 2],
  ['Write', { file_path: 'reports/seal_combo_q8_2026-12-13.md' }, 2],
  ['Write', { file_path: 'reports/prereg_new_2026-12-20.md' }, 0],
  ['Write', { file_path: 'analysis/archive/new.py' }, 0],
  ['Edit', { file_path: 'ml/paper_rule.py' }, 0],          // 確認は permissions の ask が担当
  ['Edit', { file_path: 'CLAUDE.md' }, 0],
  ['Bash', { command: 'sqlite3 suimen.db "DELETE FROM race"' }, 2],
  ['Bash', { command: "sqlite3 'file:suimen.db?mode=ro' \"SELECT count(*) FROM race\"" }, 0],
  ['Bash', { command: "sqlite3 suimen.db 'select max(updated_at) from race'" }, 0],
  ['Bash', { command: 'rm -f suimen.db-wal' }, 2],
  ['Bash', { command: 'rm -rf analysis/archive/tmp' }, 0],
  ['Bash', { command: 'rm -rf archive/' }, 2],
  ['Bash', { command: 'cp suimen.db ~/backup.db' }, 0],
  ['Bash', { command: 'cp ~/fb/x.db archive/features_x.db' }, 0],
  ['Bash', { command: 'cp x.db /mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db' }, 2],
  ['Bash', { command: 'echo hi > reports/prereg_tmq150_2026-12-12.md' }, 2],
  ['Bash', { command: 'python3 analysis/x.py > analysis/archive/out.txt 2>&1' }, 0],
  ['Bash', { command: 'git push --force origin master' }, 2],
  ['Bash', { command: 'git push -u origin claude/x' }, 0],
  ['PowerShell', { command: 'Remove-Item C:\\Users\\saqya\\suimen-collector\\suimen.db' }, 2],
  ['PowerShell', { command: 'Get-Content daily.log -Tail 20' }, 0],
  ['Read', { file_path: 'suimen.db' }, 0],
];

let bad = 0;
for (const [tool, input, want] of cases) {
  const r = spawnSync('node', [guard], {
    input: JSON.stringify({ tool_name: tool, tool_input: input, cwd: proj }),
    encoding: 'utf8', env: { ...process.env, CLAUDE_PROJECT_DIR: proj },
  });
  if (r.status !== want) { bad++; console.log('NG', tool, JSON.stringify(input), 'got', r.status, 'want', want); }
}
console.log(`${cases.length - bad}/${cases.length} ok`);
process.exit(bad ? 1 : 0);
