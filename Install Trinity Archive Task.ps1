$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $env:LOCALAPPDATA "My_RS_Watchlist\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Missing Python environment: $py" }
$runner = Join-Path $root "Run Trinity Archive.cmd"
if (-not (Test-Path $runner)) { throw "Archive runner missing" }
$name = "Trinity Momentum - Daily Data Vault"
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
# Convert 16:15 India time into this PC's local timezone.
$india = [TimeZoneInfo]::FindSystemTimeZoneById("India Standard Time")
$istTime = [DateTime]::SpecifyKind(([DateTime]::Today.AddHours(16).AddMinutes(15)),[DateTimeKind]::Unspecified)
$localTime = [TimeZoneInfo]::ConvertTime($istTime,$india,[TimeZoneInfo]::Local)
$action = New-ScheduledTaskAction -Execute $env:ComSpec -Argument ('/d /c ""' + $runner + '""') -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $localTime
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30) -ExecutionTimeLimit (New-TimeSpan -Hours 6)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description "Verified daily market refresh and private append-only Trinity research archive; no browser or orders." -Force | Out-Null
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
Get-ScheduledTaskInfo -TaskName $name | Select-Object NextRunTime,LastRunTime,LastTaskResult
Write-Host "Daily archive task installed for 16:15 IST. PC must be running and user signed in."
