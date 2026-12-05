param(
    [switch]$Report,
    [string]$StopFile,
    [string]$RequestDirectory,
    [switch]$StartMissing,
    [switch]$Watch,
    [switch]$EnableWab,
    [switch]$EnableOllama,
    [string[]]$ConnectArguments
)

$ErrorActionPreference = 'Stop'
if ($Watch -and !$StartMissing) { throw 'Watch requiere StartMissing.' }
$Mutex = [Threading.Mutex]::new($false, 'Global\CAPTIA.Continuity.Supervisor')
$OwnsMutex = $false
$Started = @{}
$RetryAfter = @{}
$Previous = $env:CAPTIA_SUPERVISOR_CONNECT_ARGS

function Get-EnvironmentPort($Name, $Default) {
    $Value = [Environment]::GetEnvironmentVariable($Name)
    if (!$Value) { return $Default }
    $Port = 0
    if (![int]::TryParse($Value, [ref]$Port) -or $Port -lt 1 -or $Port -gt 65535) {
        throw "Puerto inválido en $Name."
    }
    return $Port
}

function Test-StartRequest($Service) {
    if (!$RequestDirectory) { return $false }
    $Request = Get-Item -LiteralPath (Join-Path $RequestDirectory $Service) -ErrorAction SilentlyContinue
    return ($Request -and !$Request.PSIsContainer -and $Request.LastWriteTimeUtc -gt [DateTime]::UtcNow.AddSeconds(-90))
}

function Start-MissingService($Name, $Executable, $Arguments) {
    if (!$StartMissing) { return }
    if ($Started[$Name] -and !$Started[$Name].HasExited) { return }
    if ($RetryAfter[$Name] -and $RetryAfter[$Name] -gt [DateTime]::UtcNow) { return }
    $RetryAfter[$Name] = [DateTime]::UtcNow.AddMinutes(1)
    $ConnectToken = $env:CAPTIA_CONNECT_TOKEN
    $ConnectConfig = $env:CAPTIA_SUPERVISOR_CONNECT_ARGS
    try {
        if ($Name -ne 'Connect') {
            $env:CAPTIA_CONNECT_TOKEN = $null
            $env:CAPTIA_SUPERVISOR_CONNECT_ARGS = $null
        }
        $Started[$Name] = Start-Process -FilePath $Executable -ArgumentList $Arguments `
            -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
    } finally {
        $env:CAPTIA_CONNECT_TOKEN = $ConnectToken
        $env:CAPTIA_SUPERVISOR_CONNECT_ARGS = $ConnectConfig
    }
}

try {
    try { $OwnsMutex = $Report -or $Mutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $OwnsMutex = $true }
    if (!$OwnsMutex) { throw 'Ya hay un supervisor CAPTIA ejecutándose.' }
    $LocalPort = Get-EnvironmentPort CAPTIA_PORT 8766
    $WabPort = Get-EnvironmentPort WAB_OPERATOR_PORT 8768
    $LanPort = Get-EnvironmentPort WAB_LAN_PORT 8767
    if (@($LocalPort, $WabPort, $LanPort, 11434 | Sort-Object -Unique).Count -ne 4) {
        throw 'Los puertos configurados para CAPTIA, WAB y Ollama coinciden.'
    }
    $Python = (Get-Command python.exe -ErrorAction Stop).Source
    if ($ConnectArguments) {
        if (!$env:CAPTIA_CONNECT_TOKEN) { throw 'Falta la credencial CONNECT en este proceso.' }
        # Pass existing arguments as JSON in the child environment, never in process command lines.
        $env:CAPTIA_SUPERVISOR_CONNECT_ARGS = ConvertTo-Json -InputObject @($ConnectArguments) -Compress
    }
    do {
        if ($StopFile -and (Test-Path -LiteralPath $StopFile)) { break }
        $Processes = @(Get-CimInstance Win32_Process)
        $Listeners = @(Get-NetTCPConnection -State Listen -ErrorAction Stop)
        $Local = @($Processes | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match '(?i)(?:^|[\\/\s"])server\.py(?:[\s"]|$)' })
        $Connect = @($Processes | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match '(?i)(?:^|[\\/\s"])(?:captia_connect|supervised_connect)\.py(?:[\s"]|$)' })
        $Wab = @($Processes | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match '(?i)(?:^|[\\/\s"])wab\.py(?:[\s"]|$)' })
        $Ollama = @($Processes | Where-Object Name -eq 'ollama.exe')
        if ($Report) {
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            $Windows = Get-CimInstance Win32_OperatingSystem
            $Cpu = Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average
            $Specs = @(
                @{ id = 'local'; processes = $Local; ports = @($LocalPort) },
                @{ id = 'connect'; processes = $Connect; ports = @() },
                @{ id = 'wab'; processes = $Wab; ports = @($LanPort, $WabPort) },
                @{ id = 'ollama'; processes = $Ollama; ports = @(11434) },
                @{ id = 'ffmpeg'; processes = @($Processes | Where-Object Name -eq 'ffmpeg.exe'); ports = @() }
            )
            $Services = foreach ($Spec in $Specs) {
                $Ids = @($Spec.processes | Select-Object -ExpandProperty ProcessId)
                $Roots = @($Spec.processes | Where-Object ParentProcessId -notin $Ids)
                $Open = @($Listeners | Where-Object LocalPort -in $Spec.ports)
                $Conflicts = @($Open | Where-Object OwningProcess -notin $Ids)
                [pscustomobject]@{
                    id = $Spec.id
                    candidates = @($Roots | Select-Object -ExpandProperty ProcessId)
                    pids = @($Spec.processes | ForEach-Object {
                        @{ id = $_.ProcessId; uptimeSeconds = if ($_.CreationDate) {
                            [Math]::Max(0, [long](([DateTime]::Now - $_.CreationDate).TotalSeconds))
                        } else { $null } }
                    })
                    ports = $Spec.ports
                    listening = @($Open.LocalPort | Sort-Object -Unique)
                    conflict = [bool]$Conflicts.Count
                }
            }
            [pscustomobject]@{
                observedAt = [DateTimeOffset]::UtcNow.ToString('o')
                revision = (& git -C $PSScriptRoot rev-parse --short HEAD 2>$null)
                cpuPercent = $Cpu.Average
                ramTotalBytes = [long]$Windows.TotalVisibleMemorySize * 1024
                ramFreeBytes = [long]$Windows.FreePhysicalMemory * 1024
                gpu = @(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)
                disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {
                    @{ drive = $_.DeviceID; totalBytes = $_.Size; freeBytes = $_.FreeSpace }
                })
                services = @($Services)
            } | ConvertTo-Json -Depth 8 -Compress
            return
        }
        [pscustomobject]@{
            Local = $Local.ProcessId -join ','
            Connect = $Connect.ProcessId -join ','
            Wab = $Wab.ProcessId -join ','
            Ollama = $Ollama.ProcessId -join ','
            OccupiedPorts = ($Listeners.LocalPort | Where-Object { $_ -in $LocalPort, $WabPort, $LanPort, 11434 } | Sort-Object -Unique) -join ','
        }

        if (!$Local -and $LocalPort -notin $Listeners.LocalPort) {
            Start-MissingService Local $Python '-B -u server.py'
        }
        if ($ConnectArguments -and !$Connect -and $LocalPort -in $Listeners.LocalPort -and
            ($Listeners | Where-Object { $_.LocalPort -eq $LocalPort -and $_.OwningProcess -in $Local.ProcessId })) {
            Start-MissingService Connect $Python '-B -u supervised_connect.py'
        }
        if (($EnableWab -or (Test-StartRequest 'wab')) -and !$Wab -and $WabPort -notin $Listeners.LocalPort -and $LanPort -notin $Listeners.LocalPort) {
            Start-MissingService Wab $Python '-B -c "import captia_wab; captia_wab.start()"'
        }
        if (($EnableOllama -or (Test-StartRequest 'ollama')) -and !$Ollama -and 11434 -notin $Listeners.LocalPort) {
            $OllamaExecutable = (Get-Command ollama.exe -ErrorAction SilentlyContinue).Source
            if ($OllamaExecutable) { Start-MissingService Ollama $OllamaExecutable 'serve' }
        }
        if ($Watch) { Start-Sleep -Seconds 10 }
    } while ($Watch)
} finally {
    if ($ConnectArguments) { $env:CAPTIA_SUPERVISOR_CONNECT_ARGS = $Previous }
    if ($OwnsMutex -and !$Report) { $Mutex.ReleaseMutex() }
    $Mutex.Dispose()
}
