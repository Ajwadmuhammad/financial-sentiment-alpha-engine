# Registers (or updates) the Windows scheduled task that runs the daily monitoring update.
#
#   Task name : AlphaEngine Daily Update
#   When      : Tuesday-Saturday at 04:30 local time (after each US trading day's close; 16:00 ET is
#               02:00 in Pakistan in winter, 01:00 in summer)
#   Missed    : runs as soon as possible after a missed start (PC was off or asleep)
#   Runs as   : the current user, only while logged on (no stored password); max 2 hours
#   Log       : D:\FinancialSentimentData\logs\daily_update_<date>.log
#
# Usage (normal PowerShell, no admin needed):
#   powershell -ExecutionPolicy Bypass -File scripts\register_daily_task.ps1
# Remove:
#   Unregister-ScheduledTask -TaskName "AlphaEngine Daily Update" -Confirm:$false

param(
    [string]$Python = "C:\Users\PC\anaconda3\python.exe",
    [string]$Time = "04:30"
)

$Project = Split-Path -Parent $PSScriptRoot
$Runner = Join-Path $Project "scripts\run_daily_update.cmd"

$action = New-ScheduledTaskAction -Execute $Runner -WorkingDirectory $Project
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Tuesday, Wednesday, Thursday, Friday, Saturday -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName "AlphaEngine Daily Update" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Multi-Source Financial Sentiment & Alpha Engine: daily incremental data update" -Force |
    Select-Object TaskName, State
