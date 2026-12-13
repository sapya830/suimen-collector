' Run WSL command with no visible window. Usage: wscript.exe run_wsl_hidden.vbs <args for wsl.exe>
Set sh = CreateObject("WScript.Shell")
cmd = "wsl.exe -d Ubuntu bash /mnt/c/Users/saqya/suimen-collector/analysis/opendata/run_daily_fill.sh --apply"
sh.Run cmd, 0, False
