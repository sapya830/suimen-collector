# suimen API (site) keeper: keep the web server on port 8000 running 24h, separate from collection.
# Called by Task Scheduler "SuimenApi" at logon and every 10 min. Added 2026-12-10.
$ErrorActionPreference = 'Stop'
$root = 'C:\Users\saqya\suimen-collector'
$log  = "$root\api_keeper.log"
function L($m){ "$(Get-Date -Format s) $m" | Out-File -Append -Encoding utf8 $log }
try {
  $alive = $false
  try { $c = New-Object Net.Sockets.TcpClient; $c.Connect('127.0.0.1',8000); $alive = $c.Connected; $c.Close() } catch { $alive = $false }
  if ($alive) { exit 0 }
  $loop = (wsl -d Ubuntu -e bash -lc "pgrep -f 'bash /mnt/c/Users/saqya/suimen-collector/run_[a]pi.sh' >/dev/null && echo yes" 2>$null | Select-Object -Last 1)
  if ($loop -eq 'yes') { L 'port down but run_api.sh running (restarting) -> skip'; exit 0 }
  Start-Process -FilePath 'wsl' -ArgumentList '-d','Ubuntu','bash','/mnt/c/Users/saqya/suimen-collector/run_api.sh' -WindowStyle Hidden
  L 'launched run_api.sh'
} catch {
  L ('ERROR: ' + $_.Exception.Message)
}
exit 0
