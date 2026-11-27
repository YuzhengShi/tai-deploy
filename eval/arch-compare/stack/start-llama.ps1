# Starts (or stops) the local model server of the architecture comparison, the cell Q: Qwen3-4B-Instruct-2507 Q4_K_M on llama.cpp b12061 (Vulkan), with the
# weak-model experiment's round 2 settings (D:\tai-local-llm\speedtest-20261116.md): -c 49152 -np 1 (ONE slot) -fa on -ctk/-ctv q8_0 -t 6 -tb 12 --jinja -ngl 99.
# Differences from round 2: the scratch gateway in WSL is on this same laptop. The server listens on Windows' 127.0.0.1 only, port 18090, with an API key of its own that this
# script makes (D:\tai-local-llm\arch\api.key, never printed, never in git). It does NOT listen on a network address: this laptop's firewall has Block rules for llama-server.exe
# and is the owner's to keep. WSL reaches the server through stack/winrelay.py, which has Windows' own curl.exe make each request on the Windows side (`arch_stack.sh relay start`).
# It is started through WMI so that it belongs to no console: the shell that runs this script returns at once and the server keeps running after it.
#
#   powershell -ExecutionPolicy Bypass -File start-llama.ps1            start (writes LOCAL_LLM_KEY into ~/tai-arch/keys.env in WSL)
#   powershell -ExecutionPolicy Bypass -File start-llama.ps1 -Stop      stop it (only the server this script started: it is found by its --api-key-file)
param([switch]$Stop, [int]$Port = 18090)
$ErrorActionPreference = 'Stop'
$root = 'D:\tai-local-llm'
$dir = Join-Path $root 'arch'
New-Item -ItemType Directory -Force $dir | Out-Null
$keyFile = Join-Path $dir 'api.key'

function Get-OurServer {
    Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" | Where-Object { $_.CommandLine -like '*tai-local-llm\arch\api.key*' }
}

if ($Stop) {
    $found = @(Get-OurServer)
    foreach ($p in $found) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Output ("stopped {0} server(s) of this experiment" -f $found.Count)
    return
}

if (@(Get-OurServer).Count -gt 0) { Write-Output 'already running'; return }

# the key: made once, kept in a file outside the repository; the script never prints it
if (-not (Test-Path $keyFile)) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [IO.File]::WriteAllText($keyFile, 'sk-arch-' + (($bytes | ForEach-Object { $_.ToString('x2') }) -join ''), [Text.Encoding]::ASCII)
}

$exe = Join-Path $root 'llama-b12061-vulkan\llama-server.exe'
$model = Join-Path $root 'models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf'
$out = Join-Path $dir 'server.out.log'
$err = Join-Path $dir 'server.err.log'
$argLine = "-m `"$model`" --host 127.0.0.1 --port $Port -c 49152 -np 1 -fa on -ctk q8_0 -ctv q8_0 -t 6 -tb 12 --jinja -ngl 99 --api-key-file `"$keyFile`" --no-webui"
$cmdline = 'cmd.exe /c ""{0}" {1} 1>"{2}" 2>"{3}""' -f $exe, $argLine, $out, $err
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmdline; CurrentDirectory = $dir }
if ($r.ReturnValue -ne 0) { throw "could not start the server (WMI return value $($r.ReturnValue))" }
Write-Output "started llama-server on 127.0.0.1:$Port (cmd pid $($r.ProcessId)); the model takes ~15 s to load"

# the WSL side: the same key, in the stack's keys.env (mode 600; the address is written by `arch_stack.sh relay start`). WSL reads the key from the file itself: it is never passed
# on a command line or printed.
$bash = @'
umask 077
f="$HOME/tai-arch/keys.env"
touch "$f"
grep -v '^LOCAL_LLM_KEY=' "$f" > "$f.new" 2>/dev/null || true
{ cat "$f.new"; printf 'LOCAL_LLM_KEY=%s\n' "$(cat /mnt/d/tai-local-llm/arch/api.key)"; } > "$f"
rm -f "$f.new"
chmod 600 "$f"
echo "keys.env updated: $(cut -d= -f1 "$f" | tr '\n' ' ')"
'@
$bytes = [Text.Encoding]::ASCII.GetBytes($bash.TrimStart([char]0xFEFF).Replace("`r`n", "`n"))
$tmp = Join-Path $dir 'keys-update.sh'
[IO.File]::WriteAllBytes($tmp, $bytes)
wsl -d Ubuntu-24.04-D -u yuzheng -- bash /mnt/d/tai-local-llm/arch/keys-update.sh
Remove-Item $tmp -Force -ErrorAction SilentlyContinue
