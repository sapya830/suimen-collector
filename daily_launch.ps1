# suimen 8:00 auto-start launcher (called by Task Scheduler "SuimenDaily").
# Policy: normally warm up WSL and launch immediately. Only cold-boot when the
# clock is drifted (unconditional shutdown caused a start race and self-kill).
# Liveness check uses TCP (proxy-independent), not Invoke-WebRequest.
$ErrorActionPreference = 'Stop'
$root = 'C:\Users\saqya\suimen-collector'
$log  = "$root\launch.log"
function L($m){ "$(Get-Date -Format s) $m" | Out-File -Append -Encoding utf8 $log }

try {
  L '=== launch ==='

  # 2026-12-10: also triggered at logon. Skip outside race hours (07:00-21:00).
  $h = (Get-Date).Hour
  if ($h -lt 7 -or $h -ge 21) { L 'outside race hours -> skip'; exit 0 }

  # 2026-12-10: port 8000 is the 24h web server (run_api.sh), not collection. Alive = run_daily.sh process exists.
  $busy = (wsl -d Ubuntu -e bash -lc "pgrep -f 'bash /mnt/c/Users/saqya/suimen-collector/run_[d]aily.sh' >/dev/null && echo yes" 2>$null | Select-Object -Last 1)
  if ($busy -eq 'yes') { L 'already running -> skip'; exit 0 }

  # Warm up WSL (boots the VM if down)
  wsl -d Ubuntu -e true 2>$null

  # Measure clock drift between host and WSL
  $diff = 0
  try { $w = (wsl -d Ubuntu -e bash -lc 'date +%s' 2>$null | Select-Object -Last 1); if ($w) { $diff = [math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [int64]$w) } } catch { $diff = 0 }

  # Cold-boot to resync only when drifted > 60s (wait long, then warm up again)
  if ($diff -gt 60) {
    L ("clock drift {0}s -> cold boot" -f $diff)
    wsl --shutdown; Start-Sleep -Seconds 15; wsl -d Ubuntu -e true 2>$null; Start-Sleep -Seconds 3
  } else {
    L ("clock ok (diff={0}s)" -f $diff)
  }

  # Launch collector detached (survives Task Scheduler process lifetime)
  Start-Process -FilePath 'wsl' -ArgumentList '-d','Ubuntu','bash','/mnt/c/Users/saqya/suimen-collector/run_daily.sh' -WindowStyle Hidden
  L 'launched'
} catch {
  L ('ERROR: ' + $_.Exception.Message)
}
exit 0
