# Policybazaar VM tool install: runbook

Status on 6 December 2026: the first VM (`unowinddec01`) is done except Docker Desktop. No other VM has been touched.

## The VMs

- Portal: `https://cloudlabs.nuvepro.com/company/UpwardandOnward/home`
- Users: `unowinddec01` onwards (the range of the others was not confirmed). One shared VM password.
- Image: Windows Server 2019 Datacenter, build 17763, AWS m5a.large, 8 GB RAM, about 48 GB free. Logged in as Administrator, so a normal Command Prompt is already elevated.
- Shipped with Node.js v24.15.0 and VS Code 1.118.1 only.
- Desktop after the owner's cleanup: Recycle Bin, Visual Studio Code, Adobe Acrobat, Microsoft Edge. The other VMs should end up the same.

## Required list and result on VM 01

| Tool | Result | How |
|---|---|---|
| Node.js | v24.15.0 | already on the image |
| VS Code + Python and Jupyter extensions | done | `code --install-extension` |
| PowerShell 7 | 7.4.6 | MSI, silent |
| Git for Windows | 2.56.1 | installer, silent |
| Python 3.12 | 3.12.7 | installer, all users, on PATH |
| uv | 0.13.13 | Astral install script |
| Claude Code | 2.1.337, not signed in | npm global install |
| WSL + Ubuntu + Make | Ubuntu 22.04.1, GNU Make 4.3, as **WSL 1** | Windows feature, reboot, manual distro install |
| Docker Desktop | **not installed** | installer refuses this Windows version |

Accounts and bookmarks (OpenAI key, LangSmith account and key, Colab with the VM's Google ID, Claude Code sign-in, Edge bookmarks for Colab, LangSmith and Claude) were handled by the owner by hand on VM 01 and have not been checked or scripted.

## Open the VM

```
export VM_PASS='...'            # never write it to a file
PY=~/.acceler-vm-setup/venv/bin/python
$PY session2.py unowinddec01    # opens Chrome, starts the lab if needed, prints READY, stays open 90 minutes
$PY act2.py '[["shot","now"]]'  # screenshot to runs/session/now.png
```

To open a Command Prompt: click an empty part of the desktop, click Start at (22,779), type `cmd`, wait, press Enter. Take a screenshot before typing commands to confirm the window is there.

## Commands, in order

Each block is one line typed into Command Prompt on the VM. Screenshot after each and read the result.

Downloads:
```
cd /d %TEMP% & curl -sSfL -o pwsh.msi https://github.com/PowerShell/PowerShell/releases/download/v7.4.6/PowerShell-7.4.6-win-x64.msi & curl -sSfL -o git.exe https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe & curl -sSfL -o py312.exe https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe
```

Silent installs (about three minutes):
```
msiexec /i pwsh.msi /qn /norestart ADD_PATH=1 & start /wait "" git.exe /VERYSILENT /NORESTART /SUPPRESSMSGBOXES /NOCANCEL /SP- & start /wait "" py312.exe /quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1
```

uv:
```
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=3072; irm https://astral.sh/uv/install.ps1 | iex"
```

Claude Code and the VS Code extensions (about four minutes):
```
call npm install -g @anthropic-ai/claude-code & call code --install-extension ms-python.python --force & call code --install-extension ms-toolsai.jupyter --force
```

Verify in a **new** Command Prompt, because the old one has a stale PATH:
```
pwsh --version & git --version & uv --version & python --version & node --version & call claude --version & call code --version
```

WSL feature, then reboot:
```
dism /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
shutdown /r /t 3
```
Wait about three minutes, then start `session2.py` again.

Ubuntu and Make:
```
mkdir C:\WSL & cd /d C:\WSL & curl -sSfL -o ubuntu.zip https://aka.ms/wslubuntu2204 & tar -xf ubuntu.zip
mkdir Ubuntu & tar -xf Ubuntu_2204.1.7.0_x64.appx -C Ubuntu
cd /d C:\WSL\Ubuntu & ubuntu.exe install --root
wsl -- bash -c "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq make > /dev/null; make --version | head -1; grep PRETTY /etc/os-release; uname -r"
```
The download is about 1.1 GB and takes four to five minutes. Expected last output: `GNU Make 4.3`, `Ubuntu 22.04.1 LTS`, `4.4.0-17763-Microsoft`.

Clean up:
```
cd /d C:\WSL & del /q ubuntu.zip *.appx AppxBlockMap.xml AppxSignature.p7x & rmdir /s /q AppxMetadata
cd /d %TEMP% & del /q pwsh.msi git.exe py312.exe
```
On VM 01 the first of these was issued but its result was not confirmed. Check `dir C:\WSL` shows only `Ubuntu` and `[Content_Types].xml`.

## Docker Desktop: why it is missing

The installer was downloaded and run with `install --quiet --accept-license`. It stopped at its first check. From `C:\ProgramData\DockerDesktop\install-log-admin.txt`:

> Prerequisite failed: We've detected that you have an incompatible version of Windows. [...] Windows 10 Pro/Enterprise/Home 22H2 (19045) or Windows 11 Pro/Enterprise/Home 23H2 (22631) or above.

The same Windows build is why WSL is version 1. WSL 1 runs Ubuntu, bash and Make, but it cannot host Docker.

Options, pending an answer on what the course uses Docker for:

1. **New image from Nuvepro**: Windows 10 22H2 or Windows 11 on a machine type with nested virtualization, or a Linux VM. This is the only route to real Docker Desktop and WSL 2.
2. **The HGS Day 5 pattern**, if Docker is only used to start a few known services such as Postgres: run them as native Windows services and put a stand-in `docker` command on PATH that translates the calls the course makes. The working example is `../2-hgs/job-hgs-day5/day5_setup.sh`.
3. **A shared Linux Docker host** that each VM's `docker` command points at. Ports and file mounts behave differently from a local Docker.

## Things that went wrong, so you can avoid them

- The first Start click after connecting did nothing, and the keystrokes that followed went to the bare desktop. Always click the desktop first and confirm the window with a screenshot.
- A Command Prompt froze in the middle of a long `&` chain (no output, keys buffered). Opening a second prompt and continuing there worked. Keep chains short.
- A URL with a space fails in curl; write `%20`.
- `vmsetup session` and `vmsetup act` from the engine do not work on these VMs yet. Use `session2.py` and `act2.py`.

## Files here

- `session2.py`: open one VM and keep it open (debug port 9222).
- `act2.py`: send actions to the open VM. Actions are listed at the top of the file.
- `peek.py`, `peek2.py`, `peek3.py`: read-only looks at the portal's lab page, used when the lab would not start.
- `verify_tools.ps1`: one-shot check of every tool, written before the manual run. It has not been run on a VM. Its WSL check expects a distro named `Ubuntu` and a WSL 2 kernel string, so it needs adjusting before use.
- `recipe.json`: minimal recipe so the engine commands accept this folder as a job.
