#!/usr/bin/env node
// PreToolUse ガード（2026-12-13、reports/change_2026-12-13_claude_setup.md）
// 守るもの: 本番DB・アーカイブ・封印済み事前登録・秘密設定。
// 止めるときは exit 2 ＋ stderr（Claude に理由が返る）。それ以外は exit 0（判断しない＝通常の権限確認へ）。
// 依存なし（Node 標準のみ）。stdin の JSON が読めない等の想定外は止めずに通す（exit 0）。
'use strict';
const fs = require('fs');
const path = require('path');

function block(msg) {
  process.stderr.write('[guard] ' + msg + '\n');
  process.exit(2);
}

let raw = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  let ev;
  try { ev = JSON.parse(raw); } catch (e) { process.exit(0); }
  const tool = ev.tool_name || '';
  const inp = ev.tool_input || {};
  const proj = process.env.CLAUDE_PROJECT_DIR || ev.cwd || process.cwd();

  if (['Edit', 'Write', 'MultiEdit', 'NotebookEdit'].includes(tool)) {
    checkFile(inp.file_path || inp.notebook_path || '', proj, ev.cwd || proj);
  } else if (tool === 'Bash' || tool === 'PowerShell') {
    checkCommand(String(inp.command || ''));
  }
  process.exit(0);
});

function rel(p, proj, cwd) {
  const abs = path.resolve(cwd, p);
  const fw = abs.split(path.sep).join('/');
  // 本体でも worktree でもリポジトリ相対に直す（WSL の /mnt/c/... も同じ）
  const m = fw.match(/\/suimen-collector\/(?:\.claude\/worktrees\/[^/]+\/)?(.*)$/i);
  const r = m ? m[1] : path.relative(proj, abs).split(path.sep).join('/');
  return { abs, r };
}

function checkFile(p, proj, cwd) {
  if (!p) return;
  const { abs, r } = rel(p, proj, cwd);
  const low = r.toLowerCase();
  const base = path.basename(abs).toLowerCase();
  if (low === 'archive' || low.startsWith('archive/')) {
    block(`archive/ は読み取り専用です（${r}）。派生データは archive/features_*.db をスクリプトで作るか、別の場所に出してください。`);
  }
  if (/\.(db|db-wal|db-shm|sqlite|sqlite3)$/.test(base)) {
    block(`DBファイルは Edit/Write で触れません（${r}）。`);
  }
  if (base === '.env' || base.startsWith('.env.') || base === 'alert_config.json') {
    block(`秘密情報を含む設定ファイルです（${r}）。変更はユーザーが行います。`);
  }
  if (/^reports\/seal_[^/]*\.md$/.test(low)) {
    block(`封印記録です（${r}）。編集できません。`);
  }
  if (/^reports\/prereg_[^/]*\.md$/.test(low) && !base.includes('draft') && fs.existsSync(abs)) {
    block(`封印済みの事前登録です（${r}）。既存の prereg は書き換えられません。新しい登録は別ファイル名で作ってください。`);
  }
}

function checkCommand(cmd) {
  const c = cmd.replace(/\\/g, '/');
  // archive/ はリポジトリ直下のものだけ（analysis/archive/ は対象外）
  const ARCH = String.raw`((^|[\s"'=>])(\./)?archive/|suimen-collector/archive/)`;
  const protectedRe = new RegExp(String.raw`(suimen\.db|pckyotei_2011_2025\.db|reports/prereg_|reports/seal_)|` + ARCH, 'i');

  // 1) sqlite で本番DB・アーカイブに書き込む
  if (/sqlite3?/i.test(c) && /(suimen\.db|pckyotei)/i.test(c) &&
      /\b(insert|update|delete|drop|alter|replace|vacuum|attach|reindex)\b/i.test(c) &&
      !/mode=ro/i.test(c)) {
    block('suimen.db / アーカイブへの書き込みに見える SQL です。読むだけなら mode=ro で開いてください。');
  }
  // 2) 削除・移動
  // archive/features_*（派生DB）は対象外
  const isProt = (x) => protectedRe.test(x) && !/archive\/features_[^\s]*$/i.test(x.trim());
  const segs = c.split(/&&|\|\||;|\||\n/);
  for (const s of segs) {
    const t = s.trim();
    if (/^(sudo\s+)?(rm|del|erase|rmdir|remove-item|ri|unlink|shred|truncate)\b/i.test(t) && protectedRe.test(t)) {
      block(`保護対象の削除は止めています: ${t.slice(0, 120)}`);
    }
    if (/^(mv|move|move-item|mi|ren|rename-item)\b/i.test(t) && protectedRe.test(t)) {
      block(`保護対象の移動・改名は止めています: ${t.slice(0, 120)}`);
    }
    // 3) コピーの上書き先（最後の引数）が保護対象
    const m = t.match(/^(cp|copy|copy-item|cpi)\b(.*)$/i);
    if (m) {
      const args = m[2].trim().split(/\s+/).filter((a) => !a.startsWith('-'));
      const dest = args[args.length - 1] || '';
      if (isProt(' ' + dest)) block(`保護対象への上書きコピーは止めています: ${t.slice(0, 120)}`);
    }
    // 4) リダイレクトで上書き
    const rd = t.match(/>{1,2}\s*["']?([^\s"'|;&]+)/g) || [];
    if (rd.some((x) => isProt(' ' + x.replace(/^>{1,2}\s*["']?/, ' ')))) {
      block(`保護対象へのリダイレクトは止めています: ${t.slice(0, 120)}`);
    }
  }
  // 5) master への強制プッシュ
  if (/git\s+push\b/i.test(c) && /(--force\b|--force-with-lease\b|\s-f\b|\s\+master\b)/i.test(c) && /\bmaster\b/.test(c)) {
    block('master への強制プッシュは止めています。');
  }
}
