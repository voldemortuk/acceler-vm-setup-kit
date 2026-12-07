# Read-only tool check for the December VMs. Installs nothing, changes nothing
# (the docker hello-world test pulls one tiny image and removes its container).
# Run in Windows PowerShell:  powershell -ExecutionPolicy Bypass -File verify_tools.ps1
# Every line is  STEP <name> OK|FAIL <detail>  so a lane can parse it. ASCII only, no single quotes.
$ErrorActionPreference = "Continue"
$log = "$env:USERPROFILE\verify_tools.log"
"" | Set-Content $log

function Step($name, $ok, $detail) {
  $s = "STEP $name " + $(if ($ok) { "OK" } else { "FAIL" }) + " " + (("$detail" -replace "\s+", " ").Trim())
  if ($s.Length -gt 150) { $s = $s.Substring(0, 150) }
  $s | Tee-Object -FilePath $log -Append
}

# Run a command line through cmd so a missing program is a clean failure, return [exitcode, first output line]
function Run($cmdline) {
  $out = cmd /c "$cmdline 2>&1"
  $first = ($out | Where-Object { "$_".Trim() -ne "" } | Select-Object -First 1)
  return @($LASTEXITCODE, "$first")
}

function Check($name, $cmdline, $pattern) {
  $r = Run $cmdline
  Step $name (($r[0] -eq 0) -and ($r[1] -match $pattern)) $r[1]
}

# 0. virtualization (decides whether Docker Desktop and WSL 2 can run at all)
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cs = Get-CimInstance Win32_ComputerSystem
Step "virt" ($cs.HypervisorPresent -or $cpu.VirtualizationFirmwareEnabled) ("hypervisor=" + $cs.HypervisorPresent + " firmware=" + $cpu.VirtualizationFirmwareEnabled + " model=" + $cs.Model)

# 1. the tools, by version
Check "pwsh"    "pwsh --version"    "PowerShell 7\."
Check "git"     "git --version"     "git version"
Check "uv"      "uv --version"      "^uv "
Check "python"  "python --version"  "Python 3\.12"
Check "py312"   "uv run --no-project --python 3.12 python -c ""import sys;print(sys.version)""" "^3\.12"
Check "node"    "node --version"    "^v\d+"
Check "npm"     "npm --version"     "^\d+"
Check "claude"  "claude --version"  "\d+\.\d+"
Check "code"    "code --version"    "^\d+\.\d+"

# 2. VS Code extensions
$ext = cmd /c "code --list-extensions 2>&1"
Step "ext_python"  ($ext -contains "ms-python.python")   "ms-python.python"
Step "ext_jupyter" ($ext -contains "ms-toolsai.jupyter") "ms-toolsai.jupyter"

# 3. Docker Desktop: client present, engine answering, a container really runs
Check "docker_cli"    "docker --version" "Docker version"
Check "docker_engine" "docker info --format {{.ServerVersion}}" "^\d+\."
$h = cmd /c "docker run --rm hello-world 2>&1"
Step "docker_run" ("$h" -match "Hello from Docker") (($h | Select-Object -First 1))

# 4. WSL 2 + Ubuntu + make (wsl -l prints UTF-16, so ask the distro itself)
Check "wsl_status" "wsl --status" "."
$k = Run "wsl -d Ubuntu -- uname -r"
Step "wsl_ubuntu" (($k[0] -eq 0) -and ($k[1] -match "WSL2|microsoft")) $k[1]
Check "wsl_make" "wsl -d Ubuntu -- make --version" "GNU Make"

# 5. accounts: only reports whether something is configured, never prints a key
Step "env_openai"    ([bool]$env:OPENAI_API_KEY)    "OPENAI_API_KEY set"
Step "env_langsmith" ([bool]($env:LANGSMITH_API_KEY -or $env:LANGCHAIN_API_KEY)) "LANGSMITH_API_KEY set"
Step "claude_login"  (Test-Path "$env:USERPROFILE\.claude.json") "claude config file present"

"STEP ALL DONE" | Tee-Object -FilePath $log -Append
