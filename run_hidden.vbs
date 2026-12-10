' Run a PowerShell script with no visible window. Usage: wscript.exe run_hidden.vbs <script.ps1>
Set sh = CreateObject("WScript.Shell")
cmd = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & WScript.Arguments(0) & """"
sh.Run cmd, 0, False
