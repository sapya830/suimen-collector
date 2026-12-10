# suimen health check launcher (Task Scheduler "SuimenHealth", 09:30-21:00 every 30 min).
# Read-only check; notifies Discord only when the status changes. ASCII only.
$root = 'C:\Users\saqya\suimen-collector'
try {
  $h = (Get-Date).Hour
  if ($h -lt 9 -or $h -ge 22) { exit 0 }
  wsl -d Ubuntu -e bash /mnt/c/Users/saqya/suimen-collector/monitor/run_health.sh --notify
} catch {
  "$(Get-Date -Format s) ERROR: $($_.Exception.Message)" | Out-File -Append -Encoding ascii "$root\monitor\health_launch.log"
}
exit 0
