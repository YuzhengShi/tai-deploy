# Keeps the experiment's WSL instance (and so Docker, the orchestrator, the gateway and the containers in it) alive.
# WSL2 shuts an instance down a few seconds after its last session ends, and everything in it with it (Docker and the image builds were killed that way once during the first night).
# One `sleep infinity` session started through WMI belongs to no console and no tool call, so it outlives both.
#
#   powershell -ExecutionPolicy Bypass -File wsl-keepalive.ps1            start (also starts Docker in the instance)
#   powershell -ExecutionPolicy Bypass -File wsl-keepalive.ps1 -Stop      stop it (WSL may then shut the instance down when nothing else holds it)
param([switch]$Stop)
$ErrorActionPreference = 'Stop'
function Get-Ours {
    Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" | Where-Object { $_.CommandLine -like '*Ubuntu-24.04-D*' -and $_.CommandLine -like '*arch-keepalive*' }
}
if ($Stop) {
    $found = @(Get-Ours)
    foreach ($p in $found) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Output ("stopped {0} keepalive session(s)" -f $found.Count)
    return
}
if (@(Get-Ours).Count -gt 0) { Write-Output 'keepalive already running'; return }
$cmdline = 'wsl.exe -d Ubuntu-24.04-D -u root -- bash -c "service docker start >/dev/null 2>&1; echo arch-keepalive; exec sleep infinity"'
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmdline }
if ($r.ReturnValue -ne 0) { throw "could not start the keepalive (WMI return value $($r.ReturnValue))" }
Write-Output "keepalive started (pid $($r.ProcessId))"
