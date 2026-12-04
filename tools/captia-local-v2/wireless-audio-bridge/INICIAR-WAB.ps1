param([string]$IP, [string]$Hostname, [string]$CloudOrigin)
$ErrorActionPreference = 'Stop'
$Python = Join-Path $env:LOCALAPPDATA 'CAPTIA\WAB\venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $Python)) {
    $Python = (Get-Command python -ErrorAction Stop).Source
}
$Addresses = foreach ($Adapter in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($Adapter.OperationalStatus -ne 'Up') { continue }
    foreach ($Address in $Adapter.GetIPProperties().UnicastAddresses) {
        $Text = $Address.Address.ToString()
        if ($Text -match '^(192\.168\.|10\.|172\.(1[6-9]|2[0-9]|3[01])\.)') {
            [pscustomobject]@{ IPAddress = $Text; InterfaceAlias = $Adapter.Name }
        }
    }
}
if (!$IP -and @($Addresses).Count -eq 1) { $IP = $Addresses.IPAddress }
if (!$IP) {
    $Addresses | Format-Table IPAddress,InterfaceAlias -AutoSize | Out-Host
    $IP = Read-Host 'Escribe la IPv4 del adaptador conectado a la misma red que Android o iPhone'
}
if ($IP -notin $Addresses.IPAddress) { throw 'La IP no pertenece a un adaptador activo de esta computadora.' }
& $Python -c "import qrcode; import cryptography"
if ($LASTEXITCODE -ne 0) { throw 'El Python seleccionado requiere qrcode y cryptography para WAB.' }
$WabArgs = @('--ip', $IP)
if ($Hostname) { $WabArgs += @('--hostname', $Hostname) }
if ($CloudOrigin) {
    foreach ($Origin in $CloudOrigin.Split(',')) {
        $WabArgs += @('--cloud-origin', $Origin.Trim())
    }
}
& $Python -u (Join-Path $PSScriptRoot 'wab.py') @WabArgs
exit $LASTEXITCODE
