$ErrorActionPreference = 'Stop'
$Name = 'CAPTIA Infrastructure'
$Task = Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue
if (!$Task) { return }
$State = Join-Path $env:LOCALAPPDATA 'CAPTIA\Infrastructure'
New-Item -ItemType File -Path (Join-Path $State 'stop-supervisor') -Force | Out-Null
for ($Attempt = 0; $Attempt -lt 15; $Attempt++) {
    $Task = Get-ScheduledTask -TaskName $Name -TaskPath '\'
    if ($Task.State -ne 'Running') { break }
    Start-Sleep -Seconds 2
}
if ($Task.State -eq 'Running') { throw 'El supervisor aún no ha terminado su ciclo.' }
Unregister-ScheduledTask -InputObject $Task -Confirm:$false
