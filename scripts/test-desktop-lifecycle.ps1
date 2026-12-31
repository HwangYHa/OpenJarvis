[CmdletBinding()]
param(
    [ValidateRange(30, 900)]
    [int]$TimeoutSeconds = 300,
    [string]$Model = "qwen3.5:9b",
    [switch]$KeepArtifacts,
    [switch]$SelfTest,
    [switch]$VerifyApprovalWindow,
    [switch]$VerifyApprovalSessionExpiry,
    [switch]$InteractiveApproval,
    [string]$McpServerUrl = "",
    [string]$McpToolName = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.Net.Http
if ($VerifyApprovalSessionExpiry) {
    $VerifyApprovalWindow = $true
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$desktopExe = Join-Path $projectRoot "frontend\src-tauri\target\debug\openjarvis-desktop.exe"
$lifecycleBase = "J:\Tests\DesktopLifecycle"
$runId = "desktop-lifecycle-{0:yyyyMMdd-HHmmss}-{1}" -f (Get-Date), $PID
$runRoot = Join-Path $lifecycleBase $runId
$resultPath = Join-Path $runRoot "Results\lifecycle-result.json"
$desktopLog = Join-Path $runRoot "Logs\desktop.stdout.log"
$desktopErrorLog = Join-Path $runRoot "Logs\desktop.stderr.log"
$script:trackedProcessIds = [System.Collections.Generic.HashSet[int]]::new()
$script:managedProcesses = @{}
$script:desktopProcess = $null
$script:stdoutSubscription = $null
$script:stderrSubscription = $null
$script:stdoutSource = ""
$script:stderrSource = ""
$script:lifecycleLock = $null
$script:lifecycleLockPath = Join-Path $lifecycleBase "active-run.lock"
$script:stage = "initialization"
$script:startedAtUtc = [datetime]::UtcNow
$script:result = [ordered]@{
    run_id = $runId
    started_at_utc = $script:startedAtUtc.ToString("o")
    success = $false
    port = $null
    root = $runRoot
    checks = [ordered]@{}
    errors = @()
    processes = @()
    generations = [ordered]@{}
    remaining_process_ids = @()
    cleanup = @()
    interactive_approval = [bool]$InteractiveApproval
    mcp_test_configured = -not [string]::IsNullOrWhiteSpace($McpServerUrl)
    gui_approval_verified = $false
    failure_stage = $null
    script_error_line = $null
}

function Add-Check {
    param([string]$Name, [bool]$Passed, [string]$Detail)
    $script:result.checks[$Name] = [ordered]@{ passed = $Passed; detail = $Detail }
    if (-not $Passed) { throw "$Name failed: $Detail" }
}

function Assert-NoActiveLifecycleBackend {
    $desktopInstances = @(Get-Process -Name "openjarvis-desktop" -ErrorAction SilentlyContinue)
    if ($desktopInstances.Count -gt 0) {
        throw "OpenJarvis Desktop is already running (PID $($desktopInstances.Id -join ', ')). Close it through its UI before starting the lifecycle harness."
    }
    # A second test Desktop has a different trusted session and port, but its
    # visually identical approval window is easy to mistake for the active
    # one.  Never start another lifecycle run while a recorded test backend
    # is still alive.  This is observation only; the harness never kills an
    # earlier run because ownership cannot be reconstructed safely here.
    $active = @()
    foreach ($directory in @(Get-ChildItem -LiteralPath $lifecycleBase -Directory -ErrorAction SilentlyContinue)) {
        $serverInfo = Join-Path $directory.FullName "Config\server.json"
        if (-not (Test-Path -LiteralPath $serverInfo)) { continue }
        try {
            $record = Get-Content -LiteralPath $serverInfo -Raw | ConvertFrom-Json
            # `$PID` is PowerShell's read-only automatic variable and variable
            # names are case-insensitive. Do not name this `$pid`: that turns
            # the assignment into a caught write-to-readonly failure and hides
            # a real active lifecycle backend.
            $serverProcessId = [int]$record.pid
            if ($serverProcessId -gt 0 -and (Get-Process -Id $serverProcessId -ErrorAction SilentlyContinue)) {
                $active += "$($directory.Name) (backend PID $serverProcessId, port $($record.port))"
            }
        }
        catch {
            # A partial or malformed old artifact is not evidence that a
            # process is active, and must not prevent isolated recovery.
        }
    }
    if ($active.Count -gt 0) {
        throw "An active Desktop lifecycle backend already exists: $($active -join '; '). Close that Desktop through its UI and wait for its child to exit before starting another harness."
    }
}

function Acquire-LifecycleLock {
    New-Item -ItemType Directory -Force -Path $lifecycleBase | Out-Null
    try {
        $script:lifecycleLock = [System.IO.File]::Open(
            $script:lifecycleLockPath,
            [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
        $script:lifecycleLock.SetLength(0)
        $payload = "harness_pid=$PID`nstarted_utc=$([datetime]::UtcNow.ToString('o'))`n"
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
        $script:lifecycleLock.Write($bytes, 0, $bytes.Length)
        $script:lifecycleLock.Flush()
    }
    catch [System.IO.IOException] {
        throw "Another lifecycle harness holds $($script:lifecycleLockPath). Do not run concurrent Desktop tests."
    }
}

function Release-LifecycleLock {
    if ($null -ne $script:lifecycleLock) {
        try { $script:lifecycleLock.Dispose() } catch {}
        $script:lifecycleLock = $null
    }
}

function Get-FreeLoopbackPort {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    try {
        $listener.Start()
        return ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
    }
    finally {
        $listener.Stop()
    }
}

function Invoke-LoopbackJson {
    param([string]$Uri)
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    try {
        $client.Timeout = [TimeSpan]::FromSeconds(5)
        $response = $client.GetAsync($Uri).GetAwaiter().GetResult()
        $content = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) {
            throw "HTTP $([int]$response.StatusCode): $content"
        }
        return ($content | ConvertFrom-Json)
    }
    finally {
        $client.Dispose()
        $handler.Dispose()
    }
}

function Register-ManagedProcess {
    param([System.Diagnostics.Process]$Process, [int]$ParentId)
    # Keep a handle to the exact process instance. Later cleanup must not
    # terminate a process just because Windows reused the same PID.
    $null = $Process.Handle
    $script:managedProcesses[$Process.Id] = [pscustomobject]@{
        Process = $Process
        ParentId = $ParentId
        Started = $Process.StartTime
    }
    [void]$script:trackedProcessIds.Add($Process.Id)
}

function Update-ManagedProcesses {
    param([switch]$IncludeExitedParents)
    $queue = [System.Collections.Generic.Queue[object]]::new()
    foreach ($entry in $script:managedProcesses.Values) {
        if ($IncludeExitedParents -or -not $entry.Process.HasExited) { $queue.Enqueue($entry) }
    }
    if ($queue.Count -eq 0) { return }
    $childrenByParent = @{}
    foreach ($row in Get-CimInstance -Query 'SELECT ProcessId, ParentProcessId, CreationDate FROM Win32_Process') {
        $parentId = [int]$row.ParentProcessId
        if (-not $childrenByParent.ContainsKey($parentId)) {
            $childrenByParent[$parentId] = [System.Collections.Generic.List[object]]::new()
        }
        $childrenByParent[$parentId].Add($row)
    }
    while ($queue.Count -gt 0) {
        $parent = $queue.Dequeue()
        $parentExit = $null
        if ($parent.Process.HasExited) {
            if (-not $IncludeExitedParents) { continue }
            # A child can outlive its parent. Validate that it was created
            # during the lifetime of the exact parent captured by our handle.
            $parentExit = $parent.Process.ExitTime
        }
        foreach ($row in $childrenByParent[$parent.Process.Id]) {
            $childId = [int]$row.ProcessId
            if ($script:managedProcesses.ContainsKey($childId) -or
                $null -eq $row.CreationDate -or $row.CreationDate -lt $parent.Started.AddMilliseconds(-1) -or
                ($null -ne $parentExit -and $row.CreationDate -gt $parentExit.AddMilliseconds(1))) { continue }
            $child = Get-Process -Id $childId -ErrorAction SilentlyContinue
            if ($null -eq $child) { continue }
            try {
                if ([Math]::Abs(($child.StartTime - $row.CreationDate).TotalMilliseconds) -gt 1) { continue }
                Register-ManagedProcess -Process $child -ParentId $parent.Process.Id
                $queue.Enqueue($script:managedProcesses[$childId])
            }
            catch {
                if (-not $child.HasExited) { throw }
            }
        }
    }
}

function Test-ManagedAncestry {
    param([int]$ProcessId, [int]$AncestorId)
    $entry = $script:managedProcesses[$ProcessId]
    while ($null -ne $entry -and -not $entry.Process.HasExited) {
        if ($entry.Process.Id -eq $AncestorId) { return $true }
        $entry = $script:managedProcesses[$entry.ParentId]
    }
    return $false
}

function Get-BackendListenerPid {
    param([int]$Port)
    $owners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalAddress -in @("127.0.0.1", "0.0.0.0", "::", "::ffff:127.0.0.1") } |
        Select-Object -ExpandProperty OwningProcess -Unique)
    if ($owners.Count -eq 1) { return [int]$owners[0] }
    return 0
}

function Get-RunJson {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try { return (Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json) }
    catch { return $null }
}

function Wait-OwnedBackendHealth {
    param([int]$Port)
    $deadline = [datetime]::UtcNow.AddSeconds($TimeoutSeconds)
    $serverPath = Join-Path $runRoot "Config\server.json"
    $listenerPid = 0
    while ([datetime]::UtcNow -lt $deadline) {
        if ($script:desktopProcess.HasExited) {
            throw "Desktop PID $($script:desktopProcess.Id) exited before backend readiness (exit $($script:desktopProcess.ExitCode))."
        }
        Update-ManagedProcesses
        $listenerPid = Get-BackendListenerPid -Port $Port
        $record = Get-RunJson -Path $serverPath
        if ($null -ne $record -and $listenerPid -gt 0 -and
            [int]$record.pid -eq $listenerPid -and [int]$record.port -eq $Port -and
            $record.host -eq "127.0.0.1" -and $listenerPid -ne $script:desktopProcess.Id -and
            (Test-ManagedAncestry -ProcessId $listenerPid -AncestorId $script:desktopProcess.Id)) {
            $healthy = $false
            try { $healthy = $null -ne (Invoke-LoopbackJson "http://127.0.0.1:$Port/health") }
            catch {}
            if ($healthy -and (Get-BackendListenerPid -Port $Port) -eq $listenerPid -and
                (Test-ManagedAncestry -ProcessId $listenerPid -AncestorId $script:desktopProcess.Id)) {
                return $listenerPid
            }
        }
        Start-Sleep -Milliseconds 250
    }
    throw "Port $Port did not return HTTP 200 from a verified descendant of Desktop PID $($script:desktopProcess.Id). Last listener PID: $listenerPid."
}

function Test-BackendPortReleased {
    param([int]$Port)
    if ($Port -le 0) { return $true }
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    $listener.ExclusiveAddressUse = $true
    try { $listener.Start(); return $true }
    catch [System.Net.Sockets.SocketException] { return $false }
    finally { $listener.Stop() }
}

function Stop-ManagedProcesses {
    param([int]$Port)
    Update-ManagedProcesses -IncludeExitedParents
    if ($null -ne $script:desktopProcess -and -not $script:desktopProcess.HasExited) {
        try { $script:desktopProcess.Kill() }
        catch { if (-not $script:desktopProcess.HasExited) { throw } }
    }
    $deadline = [datetime]::UtcNow.AddSeconds(20)
    do {
        Update-ManagedProcesses -IncludeExitedParents
        foreach ($entry in $script:managedProcesses.Values) {
            if (-not $entry.Process.HasExited) {
                try { $entry.Process.Kill() }
                catch { if (-not $entry.Process.HasExited) { throw } }
            }
        }
        $remaining = @($script:managedProcesses.Values | Where-Object { -not $_.Process.HasExited } |
            ForEach-Object { $_.Process.Id } | Sort-Object)
        $portReleased = Test-BackendPortReleased -Port $Port
        if ($remaining.Count -eq 0 -and $portReleased) { break }
        Start-Sleep -Milliseconds 200
    } while ([datetime]::UtcNow -lt $deadline)
    $script:result.remaining_process_ids = $remaining
    return [pscustomobject]@{ Remaining = $remaining; PortReleased = $portReleased }
}

function Stop-LogSubscriptions {
    foreach ($entry in @(
        [pscustomobject]@{ Job = $script:stdoutSubscription; Source = $script:stdoutSource },
        [pscustomobject]@{ Job = $script:stderrSubscription; Source = $script:stderrSource }
    )) {
        $subscription = $entry.Job
        if (-not [string]::IsNullOrWhiteSpace($entry.Source)) {
            if (Get-EventSubscriber -SourceIdentifier $entry.Source -ErrorAction SilentlyContinue) {
                try { Unregister-Event -SourceIdentifier $entry.Source -ErrorAction Stop } catch {
                    $script:result.cleanup += "Could not unregister event source $($entry.Source): $($_.Exception.Message)"
                }
            }
        }
        if ($null -ne $subscription) {
            # Register-ObjectEvent -Action returns a PSEventJob on Windows
            # PowerShell 5.1. It has no action-member property; removing the job is
            # the supported way to dispose its action.
            try { Remove-Job -Job $subscription -Force -ErrorAction Stop } catch {
                $script:result.cleanup += "Could not remove event job: $($_.Exception.Message)"
            }
        }
    }
    $script:stdoutSubscription = $null
    $script:stderrSubscription = $null
    $script:stdoutSource = ""
    $script:stderrSource = ""
}

function Write-Result {
    try {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $resultPath) | Out-Null
        $script:result.finished_at_utc = (Get-Date).ToUniversalTime().ToString("o")
        $script:result.duration_ms = [int64](([datetime]::UtcNow - $script:startedAtUtc).TotalMilliseconds)
        $script:result.processes = @($script:trackedProcessIds | Sort-Object)
        $script:result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $resultPath -Encoding utf8
    }
    catch {
        [Console]::Error.WriteLine("Could not write lifecycle result JSON: " + $_.Exception.Message)
    }
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $encoding)
}

function Start-DesktopLogSubscriptions {
    $script:stdoutSource = "OpenJarvis.Lifecycle.$runId.stdout.$([guid]::NewGuid().ToString('N'))"
    $script:stderrSource = "OpenJarvis.Lifecycle.$runId.stderr.$([guid]::NewGuid().ToString('N'))"
    $script:stdoutSubscription = Register-ObjectEvent -InputObject $script:desktopProcess -EventName OutputDataReceived -SourceIdentifier $script:stdoutSource -MessageData $desktopLog -Action {
        if ($Event.SourceEventArgs.Data) { Add-Content -LiteralPath $Event.MessageData -Value $Event.SourceEventArgs.Data -Encoding utf8 }
    }
    $script:stderrSubscription = Register-ObjectEvent -InputObject $script:desktopProcess -EventName ErrorDataReceived -SourceIdentifier $script:stderrSource -MessageData $desktopErrorLog -Action {
        if ($Event.SourceEventArgs.Data) { Add-Content -LiteralPath $Event.MessageData -Value $Event.SourceEventArgs.Data -Encoding utf8 }
    }
}

function Start-TestDesktop {
    param([System.Diagnostics.ProcessStartInfo]$StartInfo)
    $script:managedProcesses = @{}
    $script:desktopProcess = [System.Diagnostics.Process]::new()
    $script:desktopProcess.StartInfo = $StartInfo
    if (-not $script:desktopProcess.Start()) { throw "Could not start test Desktop process." }
    Register-ManagedProcess -Process $script:desktopProcess -ParentId 0
    Start-DesktopLogSubscriptions
    $script:desktopProcess.BeginOutputReadLine()
    $script:desktopProcess.BeginErrorReadLine()
}

function Wait-BootstrapMarker {
    param([string]$Path, [int]$DesktopPid)
    $deadline = [datetime]::UtcNow.AddSeconds(10)
    do {
        $candidate = Get-RunJson -Path $Path
        if ($null -ne $candidate -and $candidate.PSObject.Properties["desktop_pid"] -and
            [int]$candidate.desktop_pid -eq $DesktopPid) {
            return $candidate
        }
        Start-Sleep -Milliseconds 200
    } while ([datetime]::UtcNow -lt $deadline)
    return $null
}

function Test-ApprovalWindowReady {
    param([int]$DesktopPid, [datetime]$After = [datetime]::MinValue)
    $path = Join-Path $runRoot "Results\approval-window-status.json"
    $deadline = [datetime]::UtcNow.AddSeconds(15)
    do {
        $marker = Get-RunJson -Path $path
        if ($null -ne $marker -and $marker.desktop_pid -eq $DesktopPid -and
            $marker.window_label -eq "approval" -and $marker.visible -and $marker.list_loaded) {
            $file = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
            if ($null -ne $file -and $file.LastWriteTimeUtc -gt $After) {
                return $true
            }
        }
        Start-Sleep -Milliseconds 250
    } while ([datetime]::UtcNow -lt $deadline)
    return $false
}

if ($SelfTest) {
    $selfTestSource = "OpenJarvis.Lifecycle.SelfTest.$([guid]::NewGuid().ToString('N'))"
    $script:stdoutSource = $selfTestSource
    $script:stdoutSubscription = Register-EngineEvent -SourceIdentifier $selfTestSource -Action { }
    Stop-LogSubscriptions
    if (Get-EventSubscriber -SourceIdentifier $selfTestSource -ErrorAction SilentlyContinue) {
        throw "PowerShell 5.1 event subscription was not released."
    }
    $probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $probe.ExclusiveAddressUse = $true
    try {
        $probe.Start()
        $probePort = ([System.Net.IPEndPoint]$probe.LocalEndpoint).Port
        if (Test-BackendPortReleased -Port $probePort) { throw "An occupied port was reported released." }
    }
    finally { $probe.Stop() }
    if (-not (Test-BackendPortReleased -Port $probePort)) { throw "A released port did not accept a fresh bind." }
    Write-Host "PowerShell lifecycle cleanup self-test passed."
    return
}

try {
    $script:stage = "preflight"
    if ($McpServerUrl -or $McpToolName) {
        if (-not $InteractiveApproval) {
            throw "MCP GUI verification requires -InteractiveApproval."
        }
        $mcpUri = $null
        if (-not [Uri]::TryCreate($McpServerUrl, [UriKind]::Absolute, [ref]$mcpUri) -or
            $mcpUri.Scheme -ne "https" -or -not $mcpUri.DnsSafeHost -or
            $mcpUri.UserInfo -or $mcpUri.Query -or $mcpUri.Fragment -or
            $McpServerUrl -match '[\\\r\n\t]') {
            throw "Provide a clean public HTTPS MCP URL without credentials or query."
        }
        if ($McpToolName -cnotmatch '^[A-Za-z0-9_.-]{1,128}$') {
            throw "Provide one exact MCP tool name with -McpToolName."
        }
    }
    if (-not (Test-Path -LiteralPath $desktopExe -PathType Leaf)) {
        throw "Desktop executable not found: $desktopExe. Build it before running the lifecycle harness."
    }
    Assert-NoActiveLifecycleBackend
    Acquire-LifecycleLock
    New-Item -ItemType Directory -Force -Path $lifecycleBase, $runRoot | Out-Null
    foreach ($name in "Config", "Data", "Workspace", "Logs", "Results", "AppData", "LocalAppData", "Temp", "UserProfile", "WebView2") {
        New-Item -ItemType Directory -Force -Path (Join-Path $runRoot $name) | Out-Null
    }

    try {
        $ollamaVersion = Invoke-LoopbackJson "http://127.0.0.1:11434/api/version"
        Add-Check "ollama_ready" ($null -ne $ollamaVersion) "Existing loopback Ollama responded."
    }
    catch {
        Add-Check "ollama_ready" $false ("Existing Ollama was not reachable at 127.0.0.1:11434: " + $_.Exception.GetBaseException().Message)
    }

    $port = Get-FreeLoopbackPort
    if ($port -eq 8000) { throw "Dynamic lifecycle port unexpectedly resolved to production port 8000." }
    $script:result.port = $port

    $inferenceConfig = [ordered]@{
        kind = "ollama"
        confirmed = $true
        model = $Model
    } | ConvertTo-Json
    $workspacePath = (Join-Path $runRoot "Workspace").Replace("\", "/")
    $capabilityPolicyPath = (Join-Path $runRoot "Config\capabilities.json").Replace("\", "/")
    $grants = @(
        [ordered]@{ capability = "file:write"; pattern = "file_write" }
    )
    $mcpConfig = ""
    if ($McpServerUrl) {
        $mcpHost = $mcpUri.DnsSafeHost.ToLowerInvariant()
        $grants += [ordered]@{ capability = "mcp:connect"; pattern = $mcpHost }
        $grants += [ordered]@{ capability = "mcp:execute"; pattern = "$mcpHost/$McpToolName" }
        $mcpServers = @([ordered]@{ name = "phase233_test"; url = $McpServerUrl }) |
            ConvertTo-Json -Depth 5
        Write-Utf8NoBom -Path (Join-Path $runRoot "Config\mcp-servers.json") -Content $mcpServers
        $mcpConfig = "[tools.mcp]`nenabled = true`nservers = `"mcp-servers.json`""
    }
    $capabilityPolicy = [ordered]@{
        agents = @(
            [ordered]@{
                agent_id = "orchestrator"
                grants = $grants
                deny = @()
            },
            [ordered]@{
                agent_id = "desktop"
                grants = $(if ($McpServerUrl) { @(
                    [ordered]@{ capability = "mcp:connect"; pattern = $mcpHost },
                    [ordered]@{ capability = "mcp:execute"; pattern = "$mcpHost/$McpToolName" }
                ) } else { @() })
                deny = @()
            }
        )
    } | ConvertTo-Json -Depth 5
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\inference.json") -Content $inferenceConfig
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\capabilities.json") -Content $capabilityPolicy
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\config.toml") -Content @"
[server]
host = "127.0.0.1"

[tools]
enabled = "think,calculator,file_write"
$mcpConfig

[security]
allowed_dirs = ["$workspacePath"]

[security.capabilities]
policy_path = "$capabilityPolicyPath"
"@

    $script:stage = "desktop_start"
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $desktopExe
    $psi.WorkingDirectory = $projectRoot
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_PROFILE"] = "test"
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_ROOT"] = $runRoot
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_BACKEND_PORT"] = "$port"
    if ($VerifyApprovalWindow) {
        $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_APPROVAL_WINDOW"] = "1"
    }
    if ($VerifyApprovalSessionExpiry) {
        $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_APPROVAL_TTL"] = "20"
    }
    # These are scoped to the desktop and descendants so WebView and temp
    # storage cannot reuse the operator's normal profile during the harness.
    $psi.EnvironmentVariables["USERPROFILE"] = Join-Path $runRoot "UserProfile"
    $psi.EnvironmentVariables["APPDATA"] = Join-Path $runRoot "AppData"
    $psi.EnvironmentVariables["LOCALAPPDATA"] = Join-Path $runRoot "LocalAppData"
    $psi.EnvironmentVariables["WEBVIEW2_USER_DATA_FOLDER"] = Join-Path $runRoot "WebView2"
    $psi.EnvironmentVariables["TEMP"] = Join-Path $runRoot "Temp"
    $psi.EnvironmentVariables["TMP"] = Join-Path $runRoot "Temp"

    Start-TestDesktop -StartInfo $psi
    $firstDesktopPid = $script:desktopProcess.Id

    $script:stage = "backend_readiness"
    $firstBackendPid = Wait-OwnedBackendHealth -Port $port
    $script:result.generations["first"] = [ordered]@{ desktop_pid = $firstDesktopPid; backend_pid = $firstBackendPid }
    Add-Check "backend_health" $true "HTTP 200 came from listener PID $firstBackendPid, a descendant of Desktop PID $firstDesktopPid."

    $script:stage = "model_allowlist"
    $models = Invoke-LoopbackJson "http://127.0.0.1:$port/v1/models"
    $modelIds = @($models.data | ForEach-Object { $_.id })
    Add-Check "local_model_allowlist" (($modelIds -contains "qwen3.5:9b") -and ($modelIds -contains "gpt-oss:20b")) "Both allowed local models are advertised."

    $script:stage = "bootstrap"
    $bootstrapStatusPath = Join-Path $runRoot "Results\bootstrap-status.json"
    $bootstrapStatus = Wait-BootstrapMarker -Path $bootstrapStatusPath -DesktopPid $firstDesktopPid
    $firstAuthenticated = $null -ne $bootstrapStatus -and
        $bootstrapStatus.bootstrap_authenticated -eq $true -and
        (Test-ManagedAncestry -ProcessId $firstBackendPid -AncestorId ([int]$bootstrapStatus.backend_launcher_pid))
    Add-Check "trusted_session_issued" $firstAuthenticated "Bootstrap marker belongs to Desktop PID $firstDesktopPid and the launcher of backend PID $firstBackendPid."
    $script:result.generations["first"]["bootstrap_recorded_at_unix_ms"] = [int64]$bootstrapStatus.recorded_at_unix_ms
    $script:result.generations["first"]["bootstrap_authenticated"] = $bootstrapStatus.bootstrap_authenticated
    if ($VerifyApprovalWindow) {
        $script:stage = "approval_window"
        $approvalWindowReady = Test-ApprovalWindowReady -DesktopPid $firstDesktopPid
        Add-Check "approval_window_opened" $approvalWindowReady "Visible approval WebView loaded its authenticated list."
    }
    if ($VerifyApprovalSessionExpiry) {
        $script:stage = "approval_session_expiry"
        $reconnectPath = Join-Path $runRoot "Results\approval-session-reconnected.json"
        $deadline = [datetime]::UtcNow.AddSeconds(35)
        $reconnected = $false
        do {
            $marker = Get-RunJson -Path $reconnectPath
            if ($null -ne $marker -and $marker.desktop_pid -eq $firstDesktopPid -and
                $marker.renewed_after_http_403) {
                $reconnected = $true
                break
            }
            Start-Sleep -Milliseconds 250
        } while ([datetime]::UtcNow -lt $deadline)
        Add-Check "expired_approval_session_renewed" $reconnected "The approval WebView reconnected after an authenticated expiry 403 (20s test TTL)."
        $reconnectedAt = (Get-Item -LiteralPath $reconnectPath).LastWriteTimeUtc
        $restored = (Test-ApprovalWindowReady -DesktopPid $firstDesktopPid -After $reconnectedAt) -and
            (Wait-OwnedBackendHealth -Port $port) -eq $firstBackendPid
        Add-Check "approval_list_restored_same_backend" $restored "The visible approval WebView loaded its list again on the same Desktop and Backend."
    }

    $script:stage = "approval_fail_closed"
    $approvalRejected = $false
    try {
        Invoke-LoopbackJson "http://127.0.0.1:$port/v1/security/approvals" | Out-Null
    }
    catch {
        $approvalRejected = $_.Exception.Message.StartsWith("HTTP 403:")
    }
    Add-Check "approval_fail_closed" $approvalRejected "Unauthenticated approval listing must return HTTP 403."

    Add-Check "isolated_inference_config" (Test-Path -LiteralPath (Join-Path $runRoot "Config\inference.json")) "Desktop read the prepared test-profile inference config."

    if ($InteractiveApproval) {
        # This is deliberately only a human-observation hold.  It creates no
        # approval, performs no click, and does not inject a privileged API
        # token into the test harness.  A user must initiate a normal tool
        # request from the desktop, inspect the dedicated approval window,
        # and press Enter here when finished.
        $script:stage = "interactive_approval"
        $workspace = Join-Path $runRoot "Workspace"
        Write-Host ""
        Write-Host "Interactive approval verification is ready." -ForegroundColor Cyan
        Write-Host "1. In the isolated Desktop, request: create $workspace\approval-test.txt containing 'OpenJarvis approval E2E success'."
        Write-Host "2. Open the dedicated Security approvals window, inspect the target/action, then test Approve, Deny, or Cancel."
        Write-Host "3. Confirm the file only appears after native confirmation. Press Enter here to continue lifecycle cleanup."
        if ($McpServerUrl) {
            Write-Host "MCP: In the Security approvals window, select phase233_test, review tools, then request $McpToolName with test-only JSON arguments." -ForegroundColor Cyan
            Write-Host "Check Approve, Deny/Cancel, and replay with separate requests. The harness does not assert the remote call or count clicks."
        }
        Write-Host "The Desktop remains open until you press Enter."
        $null = Read-Host
        Add-Check "interactive_approval_window_held" $true "Desktop was held for direct user approval verification; user actions are not asserted by the harness."
    }

    # A new desktop process must negotiate a new in-memory session. No
    # session material is read or written by the harness; the test-only marker
    # only proves a second successful bootstrap after the first process ended.
    $script:stage = "first_generation_shutdown"
    $firstBootstrapRecordedAt = [int64]$bootstrapStatus.recorded_at_unix_ms
    $firstShutdown = Stop-ManagedProcesses -Port $port
    Stop-LogSubscriptions
    Add-Check "first_generation_exited" ($firstShutdown.Remaining.Count -eq 0) "First Desktop and owned descendants exited. Remaining PIDs: $($firstShutdown.Remaining -join ', ')."
    Add-Check "restart_port_released" $firstShutdown.PortReleased "Isolated port $port accepted a fresh bind before restart."

    $script:stage = "desktop_restart"
    Start-TestDesktop -StartInfo $psi
    $restartDesktopPid = $script:desktopProcess.Id
    $restartBackendPid = Wait-OwnedBackendHealth -Port $port
    $script:result.generations["restart"] = [ordered]@{ desktop_pid = $restartDesktopPid; backend_pid = $restartBackendPid }
    $newProcesses = $restartDesktopPid -ne $firstDesktopPid -and $restartBackendPid -ne $firstBackendPid
    Add-Check "backend_restart_health" $newProcesses "HTTP 200 came from listener PID $restartBackendPid, a descendant of new Desktop PID $restartDesktopPid."

    $script:stage = "restart_bootstrap"
    $restartBootstrap = Wait-BootstrapMarker -Path $bootstrapStatusPath -DesktopPid $restartDesktopPid
    if ($null -ne $restartBootstrap) {
        $script:result.generations["restart"]["bootstrap_recorded_at_unix_ms"] = [int64]$restartBootstrap.recorded_at_unix_ms
        $script:result.generations["restart"]["bootstrap_authenticated"] = $restartBootstrap.bootstrap_authenticated
    }
    $fresh = $null -ne $restartBootstrap -and [int64]$restartBootstrap.recorded_at_unix_ms -gt $firstBootstrapRecordedAt
    Add-Check "restart_bootstrap_marker_fresh" $fresh "Restart marker was written by Desktop PID $restartDesktopPid later than the first marker."
    $authenticated = $null -ne $restartBootstrap -and $restartBootstrap.bootstrap_authenticated -eq $true -and
        (Test-ManagedAncestry -ProcessId $restartBackendPid -AncestorId ([int]$restartBootstrap.backend_launcher_pid))
    Add-Check "trusted_session_reissued_after_restart" $authenticated "Restart marker must authenticate the launcher of listener PID $restartBackendPid."
    if ($VerifyApprovalWindow) {
        $script:stage = "restart_approval_window"
        $restartWindowReady = Test-ApprovalWindowReady -DesktopPid $restartDesktopPid
        Add-Check "restart_approval_window_opened" $restartWindowReady "Restart created a visible approval WebView with an authenticated list."
    }
    $script:result.success = $true
}
catch {
    $script:result.errors += $_.Exception.Message
    $script:result.failure_stage = $script:stage
    $script:result.script_error_line = $_.InvocationInfo.ScriptLineNumber
    $script:result.script_stack = $_.ScriptStackTrace
    [Console]::Error.WriteLine($_.Exception.Message)
}
finally {
    try {
        if ($null -eq $script:desktopProcess) {
            $script:result.checks["managed_process_cleanup"] = [ordered]@{
                passed = $null
                detail = "No Desktop was started by this harness."
            }
        }
        else {
            $shutdown = Stop-ManagedProcesses -Port $script:result.port
            $clean = $shutdown.Remaining.Count -eq 0 -and $shutdown.PortReleased
            $script:result.checks["managed_process_cleanup"] = [ordered]@{
                passed = $clean
                detail = "Remaining owned PIDs: $($shutdown.Remaining -join ', '). Test port released: $($shutdown.PortReleased)."
            }
            if (-not $clean) {
                $script:result.success = $false
                if ($null -eq $script:result.failure_stage) { $script:result.failure_stage = "cleanup" }
            }
        }
    }
    catch {
        $script:result.success = $false
        if ($null -eq $script:result.failure_stage) { $script:result.failure_stage = "cleanup" }
        $script:result.remaining_process_ids = @($script:managedProcesses.Values |
            Where-Object { -not $_.Process.HasExited } | ForEach-Object { $_.Process.Id })
        $script:result.cleanup += "Cleanup failure: $($_.Exception.Message)"
        $script:result.checks["managed_process_cleanup"] = [ordered]@{ passed = $false; detail = "Cleanup failure recorded." }
    }
    finally {
        Stop-LogSubscriptions
        Release-LifecycleLock
        Write-Result
    }
    if (-not $KeepArtifacts -and $script:result.success) {
        # Results are required evidence, therefore successful runs remain by default.
    }
}

if (-not $script:result.success) { exit 1 }
Write-Host "Desktop lifecycle harness passed. Results: $resultPath"
) {
            throw "Provide one exact MCP tool name with -McpToolName."
        }
    }
    if (-not (Test-Path -LiteralPath $desktopExe -PathType Leaf)) {
        throw "Desktop executable not found: $desktopExe. Build it before running the lifecycle harness."
    }
    Assert-NoActiveLifecycleBackend
    Acquire-LifecycleLock
    New-Item -ItemType Directory -Force -Path $lifecycleBase, $runRoot | Out-Null
    foreach ($name in "Config", "Data", "Workspace", "Logs", "Results", "AppData", "LocalAppData", "Temp", "UserProfile", "WebView2") {
        New-Item -ItemType Directory -Force -Path (Join-Path $runRoot $name) | Out-Null
    }

    try {
        $ollamaVersion = Invoke-LoopbackJson "http://127.0.0.1:11434/api/version"
        Add-Check "ollama_ready" ($null -ne $ollamaVersion) "Existing loopback Ollama responded."
    }
    catch {
        Add-Check "ollama_ready" $false ("Existing Ollama was not reachable at 127.0.0.1:11434: " + $_.Exception.GetBaseException().Message)
    }

    $port = Get-FreeLoopbackPort
    if ($port -eq 8000) { throw "Dynamic lifecycle port unexpectedly resolved to production port 8000." }
    $script:result.port = $port

    $inferenceConfig = [ordered]@{
        kind = "ollama"
        confirmed = $true
        model = $Model
    } | ConvertTo-Json
    $workspacePath = (Join-Path $runRoot "Workspace").Replace("\", "/")
    $capabilityPolicyPath = (Join-Path $runRoot "Config\capabilities.json").Replace("\", "/")
    $capabilityPolicy = [ordered]@{
        agents = @(
            [ordered]@{
                agent_id = "orchestrator"
                grants = @(
                    [ordered]@{ capability = "file:write"; pattern = "file_write" }
                )
                deny = @()
            }
        )
    } | ConvertTo-Json -Depth 5
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\inference.json") -Content $inferenceConfig
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\capabilities.json") -Content $capabilityPolicy
    Write-Utf8NoBom -Path (Join-Path $runRoot "Config\config.toml") -Content @"
[server]
host = "127.0.0.1"

[tools]
enabled = "think,calculator,file_write"

[security]
allowed_dirs = ["$workspacePath"]

[security.capabilities]
policy_path = "$capabilityPolicyPath"
"@

    $script:stage = "desktop_start"
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $desktopExe
    $psi.WorkingDirectory = $projectRoot
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_PROFILE"] = "test"
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_ROOT"] = $runRoot
    $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_BACKEND_PORT"] = "$port"
    if ($VerifyApprovalWindow) {
        $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_APPROVAL_WINDOW"] = "1"
    }
    if ($VerifyApprovalSessionExpiry) {
        $psi.EnvironmentVariables["OPENJARVIS_DESKTOP_TEST_APPROVAL_TTL"] = "20"
    }
    # These are scoped to the desktop and descendants so WebView and temp
    # storage cannot reuse the operator's normal profile during the harness.
    $psi.EnvironmentVariables["USERPROFILE"] = Join-Path $runRoot "UserProfile"
    $psi.EnvironmentVariables["APPDATA"] = Join-Path $runRoot "AppData"
    $psi.EnvironmentVariables["LOCALAPPDATA"] = Join-Path $runRoot "LocalAppData"
    $psi.EnvironmentVariables["WEBVIEW2_USER_DATA_FOLDER"] = Join-Path $runRoot "WebView2"
    $psi.EnvironmentVariables["TEMP"] = Join-Path $runRoot "Temp"
    $psi.EnvironmentVariables["TMP"] = Join-Path $runRoot "Temp"

    Start-TestDesktop -StartInfo $psi
    $firstDesktopPid = $script:desktopProcess.Id

    $script:stage = "backend_readiness"
    $firstBackendPid = Wait-OwnedBackendHealth -Port $port
    $script:result.generations["first"] = [ordered]@{ desktop_pid = $firstDesktopPid; backend_pid = $firstBackendPid }
    Add-Check "backend_health" $true "HTTP 200 came from listener PID $firstBackendPid, a descendant of Desktop PID $firstDesktopPid."

    $script:stage = "model_allowlist"
    $models = Invoke-LoopbackJson "http://127.0.0.1:$port/v1/models"
    $modelIds = @($models.data | ForEach-Object { $_.id })
    Add-Check "local_model_allowlist" (($modelIds -contains "qwen3.5:9b") -and ($modelIds -contains "gpt-oss:20b")) "Both allowed local models are advertised."

    $script:stage = "bootstrap"
    $bootstrapStatusPath = Join-Path $runRoot "Results\bootstrap-status.json"
    $bootstrapStatus = Wait-BootstrapMarker -Path $bootstrapStatusPath -DesktopPid $firstDesktopPid
    $firstAuthenticated = $null -ne $bootstrapStatus -and
        $bootstrapStatus.bootstrap_authenticated -eq $true -and
        (Test-ManagedAncestry -ProcessId $firstBackendPid -AncestorId ([int]$bootstrapStatus.backend_launcher_pid))
    Add-Check "trusted_session_issued" $firstAuthenticated "Bootstrap marker belongs to Desktop PID $firstDesktopPid and the launcher of backend PID $firstBackendPid."
    $script:result.generations["first"]["bootstrap_recorded_at_unix_ms"] = [int64]$bootstrapStatus.recorded_at_unix_ms
    $script:result.generations["first"]["bootstrap_authenticated"] = $bootstrapStatus.bootstrap_authenticated
    if ($VerifyApprovalWindow) {
        $script:stage = "approval_window"
        $approvalWindowReady = Test-ApprovalWindowReady -DesktopPid $firstDesktopPid
        Add-Check "approval_window_opened" $approvalWindowReady "Visible approval WebView loaded its authenticated list."
    }
    if ($VerifyApprovalSessionExpiry) {
        $script:stage = "approval_session_expiry"
        $reconnectPath = Join-Path $runRoot "Results\approval-session-reconnected.json"
        $deadline = [datetime]::UtcNow.AddSeconds(35)
        $reconnected = $false
        do {
            $marker = Get-RunJson -Path $reconnectPath
            if ($null -ne $marker -and $marker.desktop_pid -eq $firstDesktopPid -and
                $marker.renewed_after_http_403) {
                $reconnected = $true
                break
            }
            Start-Sleep -Milliseconds 250
        } while ([datetime]::UtcNow -lt $deadline)
        Add-Check "expired_approval_session_renewed" $reconnected "The approval WebView reconnected after an authenticated expiry 403 (20s test TTL)."
        $reconnectedAt = (Get-Item -LiteralPath $reconnectPath).LastWriteTimeUtc
        $restored = (Test-ApprovalWindowReady -DesktopPid $firstDesktopPid -After $reconnectedAt) -and
            (Wait-OwnedBackendHealth -Port $port) -eq $firstBackendPid
        Add-Check "approval_list_restored_same_backend" $restored "The visible approval WebView loaded its list again on the same Desktop and Backend."
    }

    $script:stage = "approval_fail_closed"
    $approvalRejected = $false
    try {
        Invoke-LoopbackJson "http://127.0.0.1:$port/v1/security/approvals" | Out-Null
    }
    catch {
        $approvalRejected = $_.Exception.Message.StartsWith("HTTP 403:")
    }
    Add-Check "approval_fail_closed" $approvalRejected "Unauthenticated approval listing must return HTTP 403."

    Add-Check "isolated_inference_config" (Test-Path -LiteralPath (Join-Path $runRoot "Config\inference.json")) "Desktop read the prepared test-profile inference config."

    if ($InteractiveApproval) {
        # This is deliberately only a human-observation hold.  It creates no
        # approval, performs no click, and does not inject a privileged API
        # token into the test harness.  A user must initiate a normal tool
        # request from the desktop, inspect the dedicated approval window,
        # and press Enter here when finished.
        $script:stage = "interactive_approval"
        $workspace = Join-Path $runRoot "Workspace"
        Write-Host ""
        Write-Host "Interactive approval verification is ready." -ForegroundColor Cyan
        Write-Host "1. In the isolated Desktop, request: create $workspace\approval-test.txt containing 'OpenJarvis approval E2E success'."
        Write-Host "2. Open the dedicated Security approvals window, inspect the target/action, then test Approve, Deny, or Cancel."
        Write-Host "3. Confirm the file only appears after native confirmation. Press Enter here to continue lifecycle cleanup."
        Write-Host "The Desktop remains open until you press Enter."
        $null = Read-Host
        Add-Check "interactive_approval_window_held" $true "Desktop was held for direct user approval verification; user actions are not asserted by the harness."
    }

    # A new desktop process must negotiate a new in-memory session. No
    # session material is read or written by the harness; the test-only marker
    # only proves a second successful bootstrap after the first process ended.
    $script:stage = "first_generation_shutdown"
    $firstBootstrapRecordedAt = [int64]$bootstrapStatus.recorded_at_unix_ms
    $firstShutdown = Stop-ManagedProcesses -Port $port
    Stop-LogSubscriptions
    Add-Check "first_generation_exited" ($firstShutdown.Remaining.Count -eq 0) "First Desktop and owned descendants exited. Remaining PIDs: $($firstShutdown.Remaining -join ', ')."
    Add-Check "restart_port_released" $firstShutdown.PortReleased "Isolated port $port accepted a fresh bind before restart."

    $script:stage = "desktop_restart"
    Start-TestDesktop -StartInfo $psi
    $restartDesktopPid = $script:desktopProcess.Id
    $restartBackendPid = Wait-OwnedBackendHealth -Port $port
    $script:result.generations["restart"] = [ordered]@{ desktop_pid = $restartDesktopPid; backend_pid = $restartBackendPid }
    $newProcesses = $restartDesktopPid -ne $firstDesktopPid -and $restartBackendPid -ne $firstBackendPid
    Add-Check "backend_restart_health" $newProcesses "HTTP 200 came from listener PID $restartBackendPid, a descendant of new Desktop PID $restartDesktopPid."

    $script:stage = "restart_bootstrap"
    $restartBootstrap = Wait-BootstrapMarker -Path $bootstrapStatusPath -DesktopPid $restartDesktopPid
    if ($null -ne $restartBootstrap) {
        $script:result.generations["restart"]["bootstrap_recorded_at_unix_ms"] = [int64]$restartBootstrap.recorded_at_unix_ms
        $script:result.generations["restart"]["bootstrap_authenticated"] = $restartBootstrap.bootstrap_authenticated
    }
    $fresh = $null -ne $restartBootstrap -and [int64]$restartBootstrap.recorded_at_unix_ms -gt $firstBootstrapRecordedAt
    Add-Check "restart_bootstrap_marker_fresh" $fresh "Restart marker was written by Desktop PID $restartDesktopPid later than the first marker."
    $authenticated = $null -ne $restartBootstrap -and $restartBootstrap.bootstrap_authenticated -eq $true -and
        (Test-ManagedAncestry -ProcessId $restartBackendPid -AncestorId ([int]$restartBootstrap.backend_launcher_pid))
    Add-Check "trusted_session_reissued_after_restart" $authenticated "Restart marker must authenticate the launcher of listener PID $restartBackendPid."
    if ($VerifyApprovalWindow) {
        $script:stage = "restart_approval_window"
        $restartWindowReady = Test-ApprovalWindowReady -DesktopPid $restartDesktopPid
        Add-Check "restart_approval_window_opened" $restartWindowReady "Restart created a visible approval WebView with an authenticated list."
    }
    $script:result.success = $true
}
catch {
    $script:result.errors += $_.Exception.Message
    $script:result.failure_stage = $script:stage
    $script:result.script_error_line = $_.InvocationInfo.ScriptLineNumber
    $script:result.script_stack = $_.ScriptStackTrace
    [Console]::Error.WriteLine($_.Exception.Message)
}
finally {
    try {
        if ($null -eq $script:desktopProcess) {
            $script:result.checks["managed_process_cleanup"] = [ordered]@{
                passed = $null
                detail = "No Desktop was started by this harness."
            }
        }
        else {
            $shutdown = Stop-ManagedProcesses -Port $script:result.port
            $clean = $shutdown.Remaining.Count -eq 0 -and $shutdown.PortReleased
            $script:result.checks["managed_process_cleanup"] = [ordered]@{
                passed = $clean
                detail = "Remaining owned PIDs: $($shutdown.Remaining -join ', '). Test port released: $($shutdown.PortReleased)."
            }
            if (-not $clean) {
                $script:result.success = $false
                if ($null -eq $script:result.failure_stage) { $script:result.failure_stage = "cleanup" }
            }
        }
    }
    catch {
        $script:result.success = $false
        if ($null -eq $script:result.failure_stage) { $script:result.failure_stage = "cleanup" }
        $script:result.remaining_process_ids = @($script:managedProcesses.Values |
            Where-Object { -not $_.Process.HasExited } | ForEach-Object { $_.Process.Id })
        $script:result.cleanup += "Cleanup failure: $($_.Exception.Message)"
        $script:result.checks["managed_process_cleanup"] = [ordered]@{ passed = $false; detail = "Cleanup failure recorded." }
    }
    finally {
        Stop-LogSubscriptions
        Release-LifecycleLock
        Write-Result
    }
    if (-not $KeepArtifacts -and $script:result.success) {
        # Results are required evidence, therefore successful runs remain by default.
    }
}

if (-not $script:result.success) { exit 1 }
Write-Host "Desktop lifecycle harness passed. Results: $resultPath"
