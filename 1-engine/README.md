# Acceler VM Setup

Sets up many CloudLabs Windows VMs the same way. You describe the end state, point it at one finished sample VM, and it runs the same steps on every other VM in parallel, stops each lab afterwards and checks the result.

It ships as a Claude Code plugin (the `vm-setup` skill interviews you and writes the recipe) on top of a Python engine (`vmsetup`) that also runs without Claude from a recipe file.

## What it can do on a VM

- Edge: one tab, empty favorites bar, a chosen set of New tab page shortcuts (fixed addresses, or addresses produced by a per-account custom step), Edge closed again.
- Desktop: delete chosen icons, drag the rest into place, compare with the sample's final layout.
- Custom steps: your own Python for per-account work, such as making a copy of a notebook in each learner's own Drive.
- Around that: login, lab start, web desktop, parallel lanes, a live ticker, a stop sweep, a read-only audit.

## Install (team)

The repo is private, so a teammate needs collaborator access and `gh auth login`.

```
/plugin marketplace add <owner>/acceler-vm-setup-plugin
/plugin install acceler-vm-setup@acceler-tools
```

Then run `setup.sh` from the plugin folder once, and again after every plugin update. It builds `~/.acceler-vm-setup/venv` and checks for Google Chrome (the engine drives the installed Chrome through Playwright). macOS and Linux only.

## Use

In Claude Code: `/acceler-vm-setup:vm-setup <what the VMs should look like>`. It asks at most four questions, captures the sample VM, shows you the plan and waits for your go-ahead.

Without Claude, from a job folder that holds `recipe.json` (see `examples/recipe.example.json`):

```
export VM_PASS='...'                       # the shared VM password, only ever read from the environment
vmsetup check JOB 04 05 06                 # validate the recipe, print the plan, touch nothing
vmsetup capture JOB --user 02 --role final # screenshot and reference crop from the finished sample
vmsetup run JOB 04 05 06 --lanes 6         # set up, with a ticker; stops every lab at the end
vmsetup audit JOB 04 05 06 --lanes 6       # read-only check, the definition of done
vmsetup stop JOB 04 05 06                  # manual stop sweep
```

A job folder holds `recipe.json`, `refs/`, `state/` (resume files), `runs/` (screenshots and results) and optionally `custom/`.

## Definition of done

The engine's own OK is not enough. `vmsetup audit` starts every lab fresh and checks what a learner would see: tabs, favorites, shortcut count, the desktop layout, Edge closed, lab stopped. Shortcuts that no pixel reference can judge only get a screenshot, listed under `needs_eyes` for a person to look at.

## Limits

- It is tied to the Nuvepro CloudLabs portal and to one Windows plus Edge image at a 1360x800 viewport. Another image needs fresh references and may need the coordinates in `engine/vmsetup/core.py` adjusted. `vmsetup capture` warns when the taskbar does not match.
- Six lanes at most. Ten at once made the remote desktops fail to render.
- The password is shared across users in the portal; the tool reads it from `VM_PASS` and never writes it anywhere.

## Known quirks (each one cost a rerun)

- A rename in Colab is only written to Drive after File > Save.
- Accounts can differ: a dark Colab theme (light-theme references fail), a Colab banner, a Drive list vs grid view, a returning "Your Chrome" desktop icon, Edge opening in a small window, a "Restore pages" bubble, an autofill popup over the Add button, Edge launching itself a minute after the session starts.
- The tab right-click menu is longer on some page types, so "Close other tabs" moves; the engine falls back to closing tabs one by one.
- The portal's status text can lag a minute after a stop.
- zsh does not split an unquoted `$var` into words; the lane launcher is Python for that reason.

## Never commit job folders

They hold screenshots of client content, account names and run logs. `.gitignore` excludes `jobs/`, `runs/`, `state/` and `refs/` (the engine's own generic reference crops in `engine/vmsetup/refs/` are the one exception and contain only Edge and Windows interface pieces).

## Repo layout

```
.claude-plugin/        plugin.json, marketplace.json (marketplace name: acceler-tools)
skills/vm-setup/       the skill: interview and workflow
commands/              /vm-setup, /vm-audit, /vm-stop-all
engine/vmsetup/        the Python engine (core, flow, audit, capture, stop, lanes, session, act, cli)
examples/              recipe.example.json, custom_step_template.py
setup.sh               installs the engine
```
