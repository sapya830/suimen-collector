# Push committed-but-unpushed work on master and claude/* to origin. Push only: never add/commit/stash/checkout, never force.
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
$env:GIT_TERMINAL_PROMPT = '0'
$env:GCM_INTERACTIVE = 'never'
$log = Join-Path $PSScriptRoot 'auto_push.log'
function Write-Log($msg) { Add-Content -LiteralPath $log -Encoding UTF8 -Value ('{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg) }

$out = @(& git -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=60 push --porcelain origin 'refs/heads/master:refs/heads/master' 'refs/heads/claude/*:refs/heads/claude/*' 2>&1 | ForEach-Object { "$_" })
$code = $LASTEXITCODE

$pushed = @(); $rejected = @()
foreach ($line in $out) {
    if ($line -match "^([ *!+-])`trefs/heads/([^:]+):\S+`t(.*)$") {
        if ($matches[1] -eq '!') { $rejected += "$($matches[2]) $($matches[3])" }
        else { $pushed += $matches[2] }
    }
}

if ($code -eq 0) {
    if ($pushed.Count) { Write-Log "OK pushed: $($pushed -join ', ')" }
    else { Write-Log 'OK up-to-date' }
}
else {
    $err = @($out | Where-Object { $_ -match '^(fatal|error|remote):' }) -join ' | '
    Write-Log "FAIL exit=$code pushed: $($pushed -join ', ') rejected: $($rejected -join ', ') $err"
}
exit $code
