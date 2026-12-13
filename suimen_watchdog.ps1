# suimen watchdog: relaunch the collector if it is down during race hours.
# Called by Task Scheduler "SuimenWatchdog" every 20 min. Last line of defense.
# Liveness check uses TCP (proxy-independent). Logs every path and exceptions.
$ErrorActionPreference = 'Stop'
$root = 'C:\Users\saqya\suimen-collector'
$log  = "$root\watchdog.log"
function L($m){ "$(Get-Date -Format s) $m" | Out-File -Append -Encoding utf8 $log }

try {
  $now  = Get-Date
  $mins = $now.Hour * 60 + $now.Minute
  # Only during race hours (08:20-22:00). Otherwise exit silently.
  if ($mins -lt 500 -or $mins -ge 1320) { exit 0 }

  # 2026-12-10: the web server (port 8000) now runs 24h on its own (run_api.sh), so port 8000 no longer
  # tells whether collection is alive. Alive = run_daily.sh process exists.
  $busy = (wsl -d Ubuntu -e bash -lc "pgrep -f 'bash /mnt/c/Users/saqya/suimen-collector/run_[d]aily.sh' >/dev/null && echo yes" 2>$null | Select-Object -Last 1)
  if ($busy -eq 'yes') { exit 0 }

  # --- DOWN case ---
  $tail = ''
  if (Test-Path "$root\daily.log") { $tail = (Get-Content "$root\daily.log" -Tail 80 -Encoding UTF8) -join "`n" }
  $todayIso = $now.ToString('yyyy-MM-dd')

  # Measure WSL clock drift
  $diff = 0
  try { $w = (wsl -d Ubuntu -e bash -lc 'date +%s' 2>$null | Select-Object -Last 1); if ($w) { $diff = [math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [int64]$w) } } catch { $diff = 0 }

  # Only if today's log exists: skip on off-day / normal finish
  if ($tail -match [regex]::Escape($todayIso)) {
    if ($tail -match 'targets loaded: 0 races') { L 'off-day (targets 0) -> skip'; exit 0 }
    if ($tail -match 'all races finalized' -and $diff -lt 60) { L 'finished normally -> skip'; exit 0 }
  }

  # Throttle: skip if relaunched < 25 min ago
  $stamp = "$root\.watchdog_last"
  if (Test-Path $stamp) {
    if (((Get-Date) - (Get-Item $stamp).LastWriteTime).TotalMinutes -lt 25) { L 'down but throttled'; exit 0 }
  }

  # Cold-boot to resync if clock drifted
  if ($diff -gt 60) { L ("clock drift {0}s -> cold boot" -f $diff); wsl --shutdown; Start-Sleep -Seconds 15; wsl -d Ubuntu -e true 2>$null; Start-Sleep -Seconds 3 }

  L ("DOWN -> relaunch (diff={0}s)" -f $diff)
  Start-Process -FilePath 'wsl' -ArgumentList '-d','Ubuntu','bash','/mnt/c/Users/saqya/suimen-collector/run_daily.sh' -WindowStyle Hidden
  New-Item -ItemType File -Path $stamp -Force | Out-Null
} catch {
  L ('ERROR: ' + $_.Exception.Message)
}
exit 0
