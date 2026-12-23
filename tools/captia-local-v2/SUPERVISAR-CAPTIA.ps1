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
$Attempts = @{}
$HealthySince = @{}
$LastStatus = @{}
$Previous = $env:CAPTIA_SUPERVISOR_CONNECT_ARGS

function Write-Incident($Service, $Event) {
    if (!$Watch -or !$RequestDirectory) { return }
    $History = Join-Path (Split-Path -Parent $RequestDirectory) 'watchdog.jsonl'
    try {
        if ((Test-Path -LiteralPath $History) -and (Get-Item -LiteralPath $History).Length -ge 1MB) {
            Move-Item -LiteralPath $History -Destination "$History.previous" -Force
        }
        @{ at = [DateTimeOffset]::UtcNow.ToString('o'); service = $Service; event = $Event } |
            ConvertTo-Json -Compress | Add-Content -LiteralPath $History -Encoding UTF8
    } catch { Write-Warning 'No se pudo registrar el incidente del supervisor.' }
}

function Get-ServiceHealth($Spec, $Listeners) {
    $Ids = @($Spec.processes | Select-Object -ExpandProperty ProcessId)
    $Roots = @($Spec.processes | Where-Object ParentProcessId -notin $Ids)
    $Open = @($Listeners | Where-Object LocalPort -in $Spec.ports)
    if (@($Open | Where-Object OwningProcess -notin $Ids).Count -or
        ($Spec.id -ne 'ffmpeg' -and $Roots.Count -gt 1)) { return 'degraded' }
    if (!$Ids.Count) { return 'stopped' }
    if (!$Spec.probe) { return 'unverified' }
    if (@($Open.LocalPort | Sort-Object -Unique).Count -ne $Spec.ports.Count) { return 'degraded' }
    try {
        $Response = Invoke-RestMethod -Uri $Spec.probe -TimeoutSec 2 -MaximumRedirection 0 -ErrorAction Stop
        switch ($Spec.id) {
            'local' { if ($Response.PSObject.Properties['monseo'] -and $Response.monseo.healthy -eq $false) { return 'monseo-stalled' }; if ($Response.service -ceq 'CAPTIA LOCAL' -and $Response.ffmpeg -eq $true) { return 'operational' } }
            'wab' { if ($Response.service -ceq 'CAPTIA WAB' -and $Response.version -eq 4) { return 'operational' } }
            'ollama' { if ($Response.version -is [string] -and $Response.version -match '^\d+\.\d+\.\d+') { return 'operational' } }
        }
    } catch {
        if ($Spec.id -eq 'local' -and [int]$_.Exception.Response.StatusCode -eq 404) { return 'unverified' }
        return 'degraded'
    }
    return 'degraded'
}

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

function Test-Maintenance {
    if (!$RequestDirectory) { return $false }
    return Test-Path -LiteralPath (Join-Path (Split-Path -Parent $RequestDirectory) 'maintenance')
}

function Start-MissingService($Name, $Executable, $Arguments) {
    if (!$StartMissing -or (Test-Maintenance)) { return }
    if ($Started[$Name] -and !$Started[$Name].HasExited) { return }
    if ($RetryAfter[$Name] -and $RetryAfter[$Name] -gt [DateTime]::UtcNow) { return }
    $Attempts[$Name] = 1 + [int]$Attempts[$Name]
    $Delay = if ($Attempts[$Name] -ge 5) { 1800 } else { 30 * [Math]::Pow(2, $Attempts[$Name] - 1) }
    $RetryAfter[$Name] = [DateTime]::UtcNow.AddSeconds($Delay)
    Write-Incident $Name $(if ($Attempts[$Name] -ge 5) { 'circuit_open' } else { 'launch_attempt' })
    $ConnectToken = $env:CAPTIA_CONNECT_TOKEN
    $ConnectConfig = $env:CAPTIA_SUPERVISOR_CONNECT_ARGS
    try {
        if ($Name -ne 'Connect') {
            $env:CAPTIA_CONNECT_TOKEN = $null
            $env:CAPTIA_SUPERVISOR_CONNECT_ARGS = $null
        }
        $Started[$Name] = Start-Process -FilePath $Executable -ArgumentList $Arguments `
            -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
    } catch {
        if (!$Watch) { throw }
        Write-Incident $Name 'launch_failed'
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
        $Wab = @($Processes | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match '(?i)(?:^|[\\/\s"])wab\.py(?:[\s"]|$)|captia_wab\.start\(' })
        $Ollama = @($Processes | Where-Object Name -eq 'ollama.exe')
        $Specs = @(
                @{ id = 'local'; processes = $Local; ports = @($LocalPort); probe = "http://127.0.0.1:$LocalPort/api/health?monseo=1" },
                @{ id = 'connect'; processes = $Connect; ports = @() },
                @{ id = 'wab'; processes = $Wab; ports = @($LanPort, $WabPort); probe = "http://127.0.0.1:$WabPort/health" },
                @{ id = 'ollama'; processes = $Ollama; ports = @(11434); probe = 'http://127.0.0.1:11434/api/version' },
                @{ id = 'ffmpeg'; processes = @($Processes | Where-Object Name -eq 'ffmpeg.exe'); ports = @() }
        )
        $Health = @{}
        foreach ($Spec in $Specs) {
            $Name = $Spec.id
            $Health[$Name] = Get-ServiceHealth $Spec $Listeners
            if ($LastStatus[$Name] -ne $Health[$Name]) {
                Write-Incident $Name $Health[$Name]
                $LastStatus[$Name] = $Health[$Name]
            }
            if ($Health[$Name] -eq 'operational') {
                if (!$HealthySince[$Name]) { $HealthySince[$Name] = [DateTime]::UtcNow }
                if ($HealthySince[$Name] -lt [DateTime]::UtcNow.AddMinutes(-5)) {
                    $Attempts.Remove($Name)
                    $RetryAfter.Remove($Name)
                }
            } else { $HealthySince.Remove($Name) }
        }
        if ($Watch -and $RequestDirectory) {
            $Heartbeat = Join-Path (Split-Path -Parent $RequestDirectory) 'watchdog-heartbeat.json'
            try {
                $Snapshot = @{ observedAt = [DateTimeOffset]::UtcNow.ToString('o'); pid = $PID; services = $Health; maintenance = (Test-Maintenance) }
                [IO.File]::WriteAllText("$Heartbeat.tmp", ($Snapshot | ConvertTo-Json -Compress))
                if ([IO.File]::Exists($Heartbeat)) {
                    [IO.File]::Replace("$Heartbeat.tmp", $Heartbeat, [System.Management.Automation.Language.NullString]::Value)
                } else { [IO.File]::Move("$Heartbeat.tmp", $Heartbeat) }
            } catch { Write-Warning 'No se pudo guardar el heartbeat del supervisor.' }
        }
        if ($Report) {
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            $Windows = Get-CimInstance Win32_OperatingSystem
            $Cpu = Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average
            $Services = foreach ($Spec in $Specs) {
                $Ids = @($Spec.processes | Select-Object -ExpandProperty ProcessId)
                $Roots = @($Spec.processes | Where-Object ParentProcessId -notin $Ids)
                $Open = @($Listeners | Where-Object LocalPort -in $Spec.ports)
                $Conflicts = @($Open | Where-Object OwningProcess -notin $Ids)
                [pscustomobject]@{
                    id = $Spec.id
                    health = $Health[$Spec.id]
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
