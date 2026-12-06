param(
    [string[]]$ConnectArguments,
    [string]$VerifyConnectDevice,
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
$State = Join-Path $env:LOCALAPPDATA 'CAPTIA\Infrastructure'
if ($VerifyConnectDevice) {
    if (!$ConnectArguments -or $env:CAPTIA_CONNECT_TOKEN -cnotmatch '^[A-Za-z0-9_-]{43}$') {
        throw 'La adopcion verificada requiere la credencial existente y los argumentos de la estacion.'
    }
    & python.exe -B (Join-Path $PSScriptRoot 'captia_connect.py') @ConnectArguments --verify-device $VerifyConnectDevice
    if ($LASTEXITCODE -ne 0) { throw 'La identidad CONNECT no pudo verificarse; se conserva la configuracion.' }
}
New-Item -ItemType Directory -Path $State -Force | Out-Null
$ConfigPath = Join-Path $State 'installation.xml'
$ExistingTask = Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue
$ExistingConfig = if (Test-Path -LiteralPath $ConfigPath) { Import-Clixml -LiteralPath $ConfigPath } else { $null }
if ($ConnectArguments -and $env:CAPTIA_CONNECT_TOKEN -notmatch '^[A-Za-z0-9_-]{43}$' -and !$ExistingConfig.Token) {
    throw 'Carga en esta sesión la credencial CONNECT de la estación antes de instalar.'
}
if ($ExistingConfig) {
    $ConfigBackup = Join-Path $State ('installation.xml.backup-' + [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff'))
    Copy-Item -LiteralPath $ConfigPath -Destination $ConfigBackup
}
$StopFile = Join-Path $State 'stop-supervisor'
if (Test-Path -LiteralPath $StopFile) { Remove-Item -LiteralPath $StopFile }
$Names = 'CAPTIA_DATA','CAPTIA_PORT','CAPTIA_ENVIRONMENT','CAPTIA_CLIPPER_HOME','WAB_IP',
    'WAB_OPERATOR_PORT','WAB_LAN_PORT','WAB_DATABASE','WAB_CERT_DIR','WAB_CLOUD_ORIGINS','OLLAMA_HOST'
$Environment = @{}
if ($ExistingConfig.Environment) {
    foreach ($Variable in $ExistingConfig.Environment.Keys) {
        $Environment[$Variable] = $ExistingConfig.Environment[$Variable]
    }
}
foreach ($Variable in $Names) {
    $Value = [Environment]::GetEnvironmentVariable($Variable, 'Process')
    if ($Value) { $Environment[$Variable] = $Value }
}
$EffectiveConnectArguments = if ($ConnectArguments) { @($ConnectArguments) } else { @($ExistingConfig.ConnectArguments) }
$Token = if ($ConnectArguments -and $env:CAPTIA_CONNECT_TOKEN -match '^[A-Za-z0-9_-]{43}$') {
    ConvertTo-SecureString $env:CAPTIA_CONNECT_TOKEN -AsPlainText -Force
} else { $ExistingConfig.Token }
$EffectiveEnableWab = [bool]$EnableWab -or [bool]$ExistingConfig.EnableWab
$EffectiveEnableOllama = [bool]$EnableOllama -or [bool]$ExistingConfig.EnableOllama
@{
    Token = $Token
    Environment = $Environment
    EnableWab = $EffectiveEnableWab
    EnableOllama = $EffectiveEnableOllama
    ConnectArguments = $EffectiveConnectArguments
} | Export-Clixml -LiteralPath (Join-Path $State 'installation.xml.pending')
Move-Item -LiteralPath (Join-Path $State 'installation.xml.pending') -Destination $ConfigPath -Force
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
    -Principal $Principal -Settings $Settings -Force | Out-Null
Start-ScheduledTask -TaskName $Name -TaskPath '\'
if ($ExistingTask) { Write-Output 'CAPTIA Infrastructure actualizado sin duplicar la tarea.' }
if ($ConfigBackup) {
    $BackupHash = (Get-FileHash -LiteralPath $ConfigBackup -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output "Configuración previa preservada: $ConfigBackup SHA256=$BackupHash"
}
} finally {
    if ($OwnsInstallerMutex) { $InstallerMutex.ReleaseMutex() }
    $InstallerMutex.Dispose()
}
