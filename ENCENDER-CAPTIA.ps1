param(
    [string[]]$ConnectArguments,
    [switch]$EnableWab,
    [switch]$EnableOllama
)

$ErrorActionPreference = 'Stop'
$Task = Get-ScheduledTask -TaskName 'CAPTIA Infrastructure' -TaskPath '\' -ErrorAction SilentlyContinue
if ($Task) {
    if ($Task.State -eq 'Ready') { Start-ScheduledTask -InputObject $Task }
    elseif ($Task.State -ne 'Running') { throw 'El supervisor está deshabilitado en el Programador de tareas.' }
    return
}
& (Join-Path $PSScriptRoot 'tools\captia-local-v2\INSTALAR-SUPERVISOR.ps1') @PSBoundParameters
