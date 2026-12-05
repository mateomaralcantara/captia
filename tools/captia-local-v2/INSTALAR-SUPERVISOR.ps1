param(
    [string[]]$ConnectArguments,
    [switch]$EnableWab,
    [switch]$EnableOllama
)

$ErrorActionPreference = 'Stop'
$InstallerMutex = [Threading.Mutex]::new($false, 'Global\CAPTIA.Infrastructure.Install')
$OwnsInstallerMutex = $false
try {
    try { $OwnsInstallerMutex = $InstallerMutex.WaitOne(15000) }
    catch [Threading.AbandonedMutexException] { $OwnsInstallerMutex = $true }
    if (!$OwnsInstallerMutex) { throw 'Hay otra instalación de CAPTIA en curso.' }
$Name = 'CAPTIA Infrastructure'
if (Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue) {
    Write-Output 'CAPTIA Infrastructure ya está instalado.'
    return
}
if ($ConnectArguments -and $env:CAPTIA_CONNECT_TOKEN -notmatch '^[A-Za-z0-9_-]{43}$') {
    throw 'Carga en esta sesión la credencial CONNECT de la estación antes de instalar.'
}
$State = Join-Path $env:LOCALAPPDATA 'CAPTIA\Infrastructure'
New-Item -ItemType Directory -Path $State -Force | Out-Null
$StopFile = Join-Path $State 'stop-supervisor'
if (Test-Path -LiteralPath $StopFile) { Remove-Item -LiteralPath $StopFile }
$Names = 'CAPTIA_DATA','CAPTIA_PORT','CAPTIA_ENVIRONMENT','CAPTIA_CLIPPER_HOME','WAB_IP',
    'WAB_OPERATOR_PORT','WAB_LAN_PORT','WAB_DATABASE','WAB_CERT_DIR','WAB_CLOUD_ORIGINS','OLLAMA_HOST'
$Environment = @{}
foreach ($Variable in $Names) {
    $Value = [Environment]::GetEnvironmentVariable($Variable, 'Process')
    if ($Value) { $Environment[$Variable] = $Value }
}
$Token = if ($ConnectArguments) { ConvertTo-SecureString $env:CAPTIA_CONNECT_TOKEN -AsPlainText -Force }
@{
    Token = $Token
    Environment = $Environment
    EnableWab = [bool]$EnableWab
    EnableOllama = [bool]$EnableOllama
    ConnectArguments = @($ConnectArguments)
} | Export-Clixml -LiteralPath (Join-Path $State 'installation.xml')
$User = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$Runner = Join-Path $PSScriptRoot 'EJECUTAR-SUPERVISOR.ps1'
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $PSScriptRoot `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Runner`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $Name -TaskPath '\' -Action $Action -Trigger $Trigger `
    -Principal $Principal -Settings $Settings | Out-Null
Start-ScheduledTask -TaskName $Name -TaskPath '\'
} finally {
    if ($OwnsInstallerMutex) { $InstallerMutex.ReleaseMutex() }
    $InstallerMutex.Dispose()
}
