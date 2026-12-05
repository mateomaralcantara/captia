$ErrorActionPreference = 'Stop'
$State = Join-Path $env:LOCALAPPDATA 'CAPTIA\Infrastructure'
$Config = Import-Clixml -LiteralPath (Join-Path $State 'installation.xml')
foreach ($Entry in $Config.Environment.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($Entry.Key, $Entry.Value, 'Process')
}
if ($Config.Token) {
    $Credential = [pscredential]::new('captia-connect', $Config.Token)
    $env:CAPTIA_CONNECT_TOKEN = $Credential.GetNetworkCredential().Password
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
