#!/usr/bin/env node
// 週1回の Claude 環境点検（/claude-maint スキル用、2026-12-13）
// 読み取りのみ。書くのは reports/claude_maint/YYYY-MM-DD.md だけ。
// 使い方（Windows、リポジトリ直下）: node .claude/skills/claude-maint/maint_check.js [--no-net]
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execSync, spawnSync } = require('child_process');
const https = require('https');
const http = require('http');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const HOME = os.homedir();
const NO_NET = process.argv.includes('--no-net');
const today = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10); // JST
const outDir = path.join(ROOT, 'reports', 'claude_maint');
const out = [];
const add = (s = '') => out.push(s);

function sh(cmd, opt = {}) {
  try { return execSync(cmd, { cwd: ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 60000, ...opt }).trim(); }
  catch (e) { return 'ERR: ' + String(e.stderr || e.message).trim().split('\n')[0]; }
}
function readJson(p) { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { return null; } }
function get(url) {
  return new Promise((res) => {
    const lib = url.startsWith('https') ? https : http;
    const req = lib.get(url, { timeout: 15000, headers: { 'User-Agent': 'maint-check' } }, (r) => {
      let b = ''; r.setEncoding('utf8'); r.on('data', (c) => (b += c)); r.on('end', () => res({ code: r.statusCode, body: b }));
    });
    req.on('error', (e) => res({ code: 'ERR ' + e.code, body: '' }));
    req.on('timeout', () => { req.destroy(); res({ code: 'TIMEOUT', body: '' }); });
  });
}
function prevReport() {
  if (!fs.existsSync(outDir)) return null;
  const f = fs.readdirSync(outDir).filter((x) => /^\d{4}-\d{2}-\d{2}\.md$/.test(x) && x !== today + '.md').sort();
  return f.length ? path.join(outDir, f[f.length - 1]) : null;
}
const cmpVer = (a, b) => { const x = a.split('.').map(Number), y = b.split('.').map(Number);
  for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0); } return 0; };

(async () => {
  const prev = prevReport();
  const prevText = prev ? fs.readFileSync(prev, 'utf8') : '';
  const prevVer = (prevText.match(/^- バージョン: (\d+\.\d+\.\d+)/m) || [])[1];

  add(`# Claude 環境点検 ${today}`);
  add();
  add(`前回: ${prev ? path.basename(prev) : 'なし'}`);
  add();

  // 1. 本体
  add('## 1. Claude Code 本体');
  const ver = (sh('claude --version').match(/\d+\.\d+\.\d+/) || ['?'])[0];
  const lu = readJson(path.join(HOME, '.claude', '.last-update-result.json')) || {};
  const us = readJson(path.join(HOME, '.claude', 'settings.json')) || {};
  add(`- バージョン: ${ver}（前回 ${prevVer || '-'}）`);
  add(`- 直近の自動更新: ${lu.timestamp || '-'} ${lu.version_from || ''}→${lu.version_to || ''} ${lu.outcome || ''}`);
  add(`- 更新チャンネル: ${us.autoUpdatesChannel || '(既定 latest)'}  minimumVersion: ${us.minimumVersion || '-'}`);
  add();

  // 2. 変更履歴
  add('## 2. 変更履歴（前回版より新しい分）');
  if (NO_NET) add('- --no-net のため未取得。セッションで /changelog を確認する。');
  else {
    const r = await get('https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md');
    if (r.code !== 200) add(`- 取得失敗（${r.code}）。セッションで /changelog を確認する。`);
    else {
      const secs = r.body.split(/^## /m).slice(1).map((s) => ({ v: (s.match(/^(\d+\.\d+\.\d+)/) || [])[1], s }))
        .filter((x) => x.v && (!prevVer || cmpVer(x.v, prevVer) > 0) && cmpVer(x.v, ver) <= 0);
      if (!secs.length) add(`- 該当なし（前回 ${prevVer || '-'} → 今回 ${ver}）`);
      let lines = 0;
      for (const x of secs) {
        const body = x.s.split('\n').slice(1).filter((l) => l.trim()).slice(0, 25);
        add(`### ${x.v}`); body.forEach((l) => add(l)); lines += body.length;
        if (lines > 150) { add('（以下省略。全文は /changelog）'); break; }
      }
    }
  }
  add();

  // 3. プラグイン・マーケットプレイス・スキル
  add('## 3. プラグイン・マーケットプレイス・スキル');
  const km = readJson(path.join(HOME, '.claude', 'plugins', 'known_marketplaces.json')) || {};
  for (const [k, v] of Object.entries(km)) add(`- マーケットプレイス ${k}: 最終更新 ${v.lastUpdated || '-'}（${(v.source && v.source.repo) || ''}）`);
  const ip = readJson(path.join(HOME, '.claude', 'plugins', 'installed_plugins.json'));
  const plist = ip && ip.plugins ? Object.keys(ip.plugins) : [];
  add(`- ローカル導入プラグイン: ${plist.length ? plist.join(', ') : 'なし'}`);
  add('- claude.ai アカウントのプラグイン: セッションで ListPlugins を実行して下の表に書く（有効数・前回からの増減）');
  const synced = path.join(HOME, '.claude', 'skills', 'synced');
  let sk = [];
  if (fs.existsSync(synced)) for (const d of fs.readdirSync(synced)) {
    const p = path.join(synced, d); if (fs.statSync(p).isDirectory()) sk = sk.concat(fs.readdirSync(p));
  }
  add(`- アカウント同期スキル: ${sk.length} 本`);
  const repoSk = fs.existsSync(path.join(ROOT, '.claude', 'skills')) ? fs.readdirSync(path.join(ROOT, '.claude', 'skills')) : [];
  add(`- リポジトリのスキル: ${repoSk.join(', ') || 'なし'}`);
  add();

  // 4. リポジトリ側の設定差分（直近7日）
  add('## 4. エージェント・スキル・設定の変更（直近7日のコミット）');
  const gl = sh('git log --since=7.days --format="%h %ad %s" --date=short -- .claude CLAUDE.md');
  add(gl ? gl.split('\n').map((l) => '- ' + l).join('\n') : '- なし');
  const st = sh('git status --porcelain -- .claude CLAUDE.md');
  add(`- 未コミット: ${st ? st.replace(/\n/g, ' / ') : 'なし'}`);
  add();

  // 5. 回帰確認（読み取りのみ）
  add('## 5. 代表タスクの回帰確認（読み取りのみ）');
  const rows = [];
  for (const p of ['/pc', '/lab', '/m']) { const r = await get('http://127.0.0.1:8000' + p); rows.push([`API ${p}`, r.code === 200 ? 'OK' : 'NG', String(r.code)]); }
  const g = spawnSync('node', [path.join(ROOT, '.claude', 'hooks', 'test_guard.js')], { encoding: 'utf8', timeout: 60000 });
  rows.push(['ガード hook テスト', g.status === 0 ? 'OK' : 'NG', (g.stdout || g.stderr || '').trim().split('\n').pop()]);
  const files = ['run_paper.py', 'run_alerts.py', 'start.py', 'collector/scheduler.py', 'api/server.py', 'ml/predict.py', 'ml/paper_rule.py', 'ml/paper_win.py', 'ml/paper_tmq150.py', 'monitor/health_check.py'];
  const wslRoot = ROOT.replace(/^([A-Za-z]):[\\/]/, (m, d) => `/mnt/${d.toLowerCase()}/`).replace(/\\/g, '/');
  const mainRoot = '/mnt/c/Users/saqya/suimen-collector';
  const pyCode = "import ast,sys\nfor f in sys.argv[1:]: ast.parse(open(f,encoding='utf-8').read(), f)\nprint('OK', len(sys.argv)-1)";
  const ps = spawnSync('wsl', ['-e', `${mainRoot}/.venv/bin/python3`, '-c', pyCode, ...files.map((f) => `${wslRoot}/${f}`)], { encoding: 'utf8', timeout: 90000 });
  rows.push(['主要スクリプト構文（WSL venv）', ps.status === 0 ? 'OK' : 'NG', (ps.stdout || ps.stderr || '').trim().split('\n').pop().slice(0, 120)]);
  const pg = spawnSync('wsl', ['-e', 'pgrep', '-fc', 'start.py|run_paper.py|run_alerts.py'], { encoding: 'utf8', timeout: 30000 });
  rows.push(['収集・paper・通知プロセス数', 'INFO', (pg.stdout || '0').trim() + '（開催時間外は0でよい）']);
  add('| 項目 | 結果 | 詳細 |'); add('|---|---|---|');
  rows.forEach((r) => add(`| ${r[0]} | ${r[1]} | ${String(r[2]).replace(/\|/g, '/')} |`));
  add();

  // 6. 手作業欄
  add('## 6. 判断・対応（セッションで記入）');
  add('- 破壊的変更・新機能で影響するもの:');
  add('- プラグイン更新の中身確認（hooks / .mcp.json / scripts の差分）:');
  add('- 月1回の /doctor（第1週のみ）:');
  add('- 対応（無し／stable 固定／版戻し 等）:');

  fs.mkdirSync(outDir, { recursive: true });
  const f = path.join(outDir, today + '.md');
  fs.writeFileSync(f, out.join('\n') + '\n', 'utf8');
  const ng = rows.filter((r) => r[1] === 'NG').length;
  console.log(`${path.relative(ROOT, f)}  version=${ver}  NG=${ng}`);
})();
