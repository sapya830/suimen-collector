# Weekly Claude environment check (read-only except the two output files below).
# Usage (PowerShell, repo root):  powershell -ExecutionPolicy Bypass -File ops\claude\weekly_check.ps1 [-Monthly]
# Writes:
#   ops/claude/update_log.md      - appends one dated entry (commit it after filling the manual items)
#   ops/claude/snapshot.json      - current state, used to show what changed since the last run
# It does not update, install or remove anything.
param([switch]$Monthly)

$ErrorActionPreference = 'Continue'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$H = Join-Path $env:USERPROFILE '.claude'
$SnapPath = Join-Path $PSScriptRoot 'snapshot.json'
$LogPath = Join-Path $PSScriptRoot 'update_log.md'
$Utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-DirHash($dir) {
    if (-not (Test-Path $dir)) { return $null }
    $items = Get-ChildItem $dir -Recurse -File -Force -ErrorAction SilentlyContinue |
        Sort-Object FullName | ForEach-Object { $_.FullName.Substring($dir.Length) + '|' + $_.Length + '|' + $_.LastWriteTimeUtc.Ticks }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $bytes = $sha.ComputeHash($Utf8.GetBytes(($items -join "`n")))
    return ([BitConverter]::ToString($bytes) -replace '-', '').Substring(0, 12)
}

# 1. Claude Code version / update state
$version = (& claude --version 2>$null) -join ' '
$lastUpd = $null
if (Test-Path "$H\.last-update-result.json") { $lastUpd = Get-Content "$H\.last-update-result.json" -Raw -Encoding UTF8 | ConvertFrom-Json }
$channel = $null
if (Test-Path "$H\settings.json") { $channel = (Get-Content "$H\settings.json" -Raw -Encoding UTF8 | ConvertFrom-Json).autoUpdatesChannel }
$envDisable = [Environment]::GetEnvironmentVariable('DISABLE_AUTOUPDATER', 'User')

# 2. Account skills (synced from claude.ai)
$skills = @{}
Get-ChildItem "$H\skills\synced\*\manifest.json" -ErrorAction SilentlyContinue | ForEach-Object {
    (Get-Content $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json).skills | ForEach-Object { $skills[$_.name] = $_.updatedAt }
}

# 3. Official marketplace plugins (local copy): per-plugin content hash
$plugins = @{}
$mk = "$H\plugins\marketplaces\claude-plugins-official"
foreach ($sub in 'plugins', 'external_plugins') {
    Get-ChildItem (Join-Path $mk $sub) -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $plugins["$sub/$($_.Name)"] = Get-DirHash $_.FullName
    }
}

# 4. Project-level Claude config in this repo
$proj = @{}
foreach ($p in '.claude\skills', '.claude\agents', '.claude\hooks') {
    $proj[$p] = Get-DirHash (Join-Path $Repo $p)
}
foreach ($f in '.claude\settings.json', 'CLAUDE.md') {
    $fp = Join-Path $Repo $f
    if (Test-Path $fp) { $proj[$f] = (Get-FileHash $fp -Algorithm SHA256).Hash.Substring(0, 12) }
}
$claudeMdLines = @(Get-Content (Join-Path $Repo 'CLAUDE.md') -Encoding UTF8).Count

# 5. Regression checks (read-only)
function Get-Http($url) {
    try { (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 'NG' }
}
$pc = Get-Http 'http://127.0.0.1:8000/pc'
$lab = Get-Http 'http://127.0.0.1:8000/lab'
[Console]::OutputEncoding = $Utf8
$health = (& wsl -e bash -c 'cd /mnt/c/Users/saqya/suimen-collector && ./.venv/bin/python3 -u monitor/health_check.py 2>&1 | tail -3') -join ' / '

# Diff against previous snapshot
$prev = $null
if (Test-Path $SnapPath) { $prev = Get-Content $SnapPath -Raw -Encoding UTF8 | ConvertFrom-Json }
function Compare-Map($old, $new) {
    $changes = @()
    $oldMap = @{}
    if ($old) { $old.PSObject.Properties | ForEach-Object { $oldMap[$_.Name] = $_.Value } }
    foreach ($k in ($new.Keys | Sort-Object)) {
        if (-not $oldMap.ContainsKey($k)) { $changes += "+ $k" }
        elseif ("$($oldMap[$k])" -ne "$($new[$k])") { $changes += "~ $k" }
    }
    foreach ($k in ($oldMap.Keys | Sort-Object)) { if (-not $new.ContainsKey($k)) { $changes += "- $k" } }
    return $changes
}
$dSkills = Compare-Map $prev.skills $skills
$dPlugins = Compare-Map $prev.plugins $plugins
$dProj = Compare-Map $prev.project $proj

$now = Get-Date -Format 'yyyy-MM-dd HH:mm'
$snap = [ordered]@{ checked_at = $now; version = $version; skills = $skills; plugins = $plugins; project = $proj }
[IO.File]::WriteAllText($SnapPath, ($snap | ConvertTo-Json -Depth 4), $Utf8)

function Fmt($list) { if (-not $prev) { 'baseline (first run)' } elseif ($list.Count -eq 0) { 'none' } else { ($list -join ', ') } }
$kind = if ($Monthly) { 'weekly+monthly' } else { 'weekly' }
$lines = @(
    '',
    "## $now ($kind)",
    '',
    "- version: $version / last update: $($lastUpd.outcome) $($lastUpd.version_from) -> $($lastUpd.version_to) ($($lastUpd.timestamp))",
    "- autoUpdatesChannel: $channel / DISABLE_AUTOUPDATER(user env): $envDisable",
    "- account skills changed: $(Fmt $dSkills)",
    "- official marketplace plugins changed: $(Fmt $dPlugins)",
    "- project .claude / CLAUDE.md changed: $(Fmt $dProj) / CLAUDE.md lines: $claudeMdLines",
    "- regression: /pc $pc, /lab $lab, health: $health",
    '- /changelog notes (manual): ',
    '- plugin diffs reviewed (manual): ',
    '- action / decision (manual): '
)
if ($Monthly) { $lines += '- /doctor result (manual): ' }
[IO.File]::AppendAllText($LogPath, (($lines -join "`n") + "`n"), $Utf8)
$lines -join "`n"
