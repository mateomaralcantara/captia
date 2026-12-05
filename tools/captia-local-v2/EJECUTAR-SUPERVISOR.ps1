$ErrorActionPreference = 'Stop'
$State = Join-Path $env:LOCALAPPDATA 'CAPTIA\Infrastructure'
$Config = Import-Clixml -LiteralPath (Join-Path $State 'installation.xml')
foreach ($Entry in $Config.Environment.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($Entry.Key, $Entry.Value, 'Process')
}
if ($Config.Token -is [Security.SecureString]) {
    $Credential = [pscredential]::new('captia-connect', $Config.Token)
    $env:CAPTIA_CONNECT_TOKEN = $Credential.GetNetworkCredential().Password
} elseif (@($Config.ConnectArguments | Where-Object { $_ }).Count -gt 0) {
    throw 'La credencial CONNECT almacenada no es utilizable. No se inicia otra instancia ni se reemplaza.'
} else {
    $env:CAPTIA_CONNECT_TOKEN = $null
}
$env:CAPTIA_INFRASTRUCTURE_CONTROL = '1'
$Options = @{
    StartMissing = $true
    Watch = $true
    EnableWab = [bool]$Config.EnableWab
    EnableOllama = [bool]$Config.EnableOllama
    ConnectArguments = [string[]]$Config.ConnectArguments
    StopFile = Join-Path $State 'stop-supervisor'
    RequestDirectory = Join-Path $State 'Requests'
}
& (Join-Path $PSScriptRoot 'SUPERVISAR-CAPTIA.ps1') @Options | Out-Null
