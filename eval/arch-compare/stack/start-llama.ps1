# Starts (or stops) the local model server of the architecture comparison, the cell Q: Qwen3-4B-Instruct-2507 Q4_K_M on llama.cpp b12061 (Vulkan), with the
# weak-model experiment's round 2 settings (D:\tai-local-llm\speedtest-20261116.md): -c 49152 -np 1 (ONE slot) -fa on -ctk/-ctv q8_0 -t 6 -tb 12 --jinja -ngl 99.
# Differences from round 2: the server is reached by the scratch gateway in WSL on this same laptop, so it listens on the address of the WSL virtual switch (not on
# 127.0.0.1 and not through a tunnel), on port 18090, with an API key of its own that this script makes (D:\tai-local-llm\arch\api.key, never printed, never in git).
#
#   powershell -ExecutionPolicy Bypass -File start-llama.ps1            start (writes the WSL side's LOCAL_LLM_KEY / LOCAL_LLM_BASE into ~/tai-arch/keys.env)
#   powershell -ExecutionPolicy Bypass -File start-llama.ps1 -Stop      stop it
param([switch]$Stop, [int]$Port = 18090)
$ErrorActionPreference = 'Stop'
$root = 'D:\tai-local-llm'
$dir = Join-Path $root 'arch'
New-Item -ItemType Directory -Force $dir | Out-Null
$pidFile = Join-Path $dir 'server.pid'

if ($Stop) {
    if (Test-Path $pidFile) {
        $p = [int](Get-Content $pidFile)
        Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
        Remove-Item $pidFile -Force
        Write-Output "stopped the server (pid $p)"
    } else { Write-Output 'no pid file: nothing to stop' }
    return
}

if ((Test-Path $pidFile) -and (Get-Process -Id ([int](Get-Content $pidFile)) -ErrorAction SilentlyContinue)) {
    Write-Output "already running (pid $(Get-Content $pidFile))"; return
}

# the key: made once, kept in a file outside the repository
$keyFile = Join-Path $dir 'api.key'
if (-not (Test-Path $keyFile)) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [IO.File]::WriteAllText($keyFile, 'sk-arch-' + (($bytes | ForEach-Object { $_.ToString('x2') }) -join ''), [Text.Encoding]::ASCII)
}

# the address WSL reaches this machine at: the virtual switch's own address
$ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'vEthernet (WSL*)' | Select-Object -First 1).IPAddress
if (-not $ip) { throw 'no vEthernet (WSL) address: is WSL running?' }

$args = @('-m', (Join-Path $root 'models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf'), '--host', $ip, '--port', "$Port", '-c', '49152', '-np', '1', '-fa', 'on',
          '-ctk', 'q8_0', '-ctv', 'q8_0', '-t', '6', '-tb', '12', '--jinja', '-ngl', '99', '--api-key-file', $keyFile, '--no-webui')
$proc = Start-Process -FilePath (Join-Path $root 'llama-b12061-vulkan\llama-server.exe') -ArgumentList $args -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $dir 'server.out.log') -RedirectStandardError (Join-Path $dir 'server.err.log')
Set-Content -Path $pidFile -Value $proc.Id
Write-Output "started llama-server (pid $($proc.Id)) on ${ip}:$Port; the model takes ~20 s to load"

# the WSL side: the same key and the address, in the stack's keys.env (mode 600); the key is copied by WSL itself from the file, never passed on a command line
$unixKey = '/mnt/d/tai-local-llm/arch/api.key'
$script = "umask 077; f=`$HOME/tai-arch/keys.env; touch `$f; grep -v '^LOCAL_LLM_' `$f > `$f.new 2>/dev/null; { cat `$f.new; printf 'LOCAL_LLM_KEY=%s\n' `"`$(cat $unixKey)`"; printf 'LOCAL_LLM_BASE=http://${ip}:${Port}/v1\n'; } > `$f; rm -f `$f.new; chmod 600 `$f; echo keys.env updated"
wsl -d Ubuntu-24.04-D -u yuzheng -- bash -c $script
