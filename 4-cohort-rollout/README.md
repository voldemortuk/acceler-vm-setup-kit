# Cohort rollout: many VMs in parallel

The tooling used to prepare 17 Windows VMs for the Policybazaar Day 1 cohort in December 2026. Use it for the next cohort. It opens one hidden Chrome per VM, sends the same clicks and keystrokes to each, and shows you one combined screenshot so you can check every VM at a glance.

Do the one-time setup in the top-level `README.md` first. Everything below runs from this folder.

## What you need from the program owner

- The portal user name pattern (for example `unowinddec01` to `unowinddec17`) and the shared VM password.
- The Google ID and password for each VM, if the VMs need a Google sign-in.
- The list of things each VM must end up with. Get one VM approved before you repeat it on the rest.

Passwords go in environment variables only. Never write them to a file, and never paste or bookmark the web desktop link, because it contains the VM login.

## Settings

| Variable | Meaning | Default |
|---|---|---|
| `VM_PASS` | VM password, required by `lane.py`, `stop_labs.py`, `start_labs.py` | none |
| `VM_PREFIX` | user name without the number | `unowinddec` |
| `PORTAL_URL` | portal home page | the UpwardandOnward portal |
| `VM_COUNT`, `TICKER_TITLE` | how many VMs the ticker shows, and its heading | 17, "VM setup" |

`stop_labs.py` and `start_labs.py` take `--prefix` and `--login-url` instead of the variables.

## The loop

```
PY=~/.acceler-vm-setup/venv/bin/python
export VM_PASS='...' VM_PREFIX=unowinddec

# 1. open a lane per VM (debug port 93NN). It starts the lab if needed and prints READY in runs/<user>/lane.log
for n in 01 02 03; do mkdir -p runs/$VM_PREFIX$n; nohup $PY lane.py $VM_PREFIX$n 93$n > runs/$VM_PREFIX$n/lane.log 2>&1 & done

# 2. send the same actions to every lane, then look at runs/montage.png
./lanes.sh '[["click",22,779],["wait",3500],["type","powershell"],["wait",4500],["press","Enter"],["wait",9000],["shot","p0"]]' p0 01 02 03

# 3. close the lanes when you are done (the labs keep running)
for n in 01 02 03; do touch runs/$VM_PREFIX$n/close; done

# 4. stop or start labs from the portal, with a status line per VM
$PY -I stop_labs.py --prefix $VM_PREFIX --lanes 6 01 02 03
$PY -I start_labs.py --prefix $VM_PREFIX --lanes 6 01 02 03
```

The actions are listed at the top of `actl.py`. All coordinates assume the 1360x800 page the lane opens. Take a screenshot after every step and read it before the next one.

## Files

- `lane.py USER PORT`: one VM session. Ends after 9000 seconds or when `runs/<user>/close` exists.
- `actl.py USER PORT '<actions>'`: actions for one lane. `lanes.sh '<actions>' SHOT NN ...`: the same for many lanes, plus the montage.
- `type_secret.py`: types the `SECRET` variable into the focused field of the lane on `PORT`. Use it for Google passwords.
- `promo.sh NN`: switches off "Show promoted links" on the Edge new-tab page, only if it is on.
- `hover.sh NN Y X0 DX`: hovers the seven new-tab tiles and saves their links to `runs/hover_NN.png`.
- `mark.py` and `ticker.py`: a per-VM checklist at http://127.0.0.1:8802. Edit `STEPS` in `mark.py` for your cohort.
- `actions/`: the action lists from the December run. They are examples, so check the coordinates on one VM first.
  - `day1_script.json`: removes unwanted desktop shortcuts, downloads the setup script from Drive, checks its SHA-256 and runs it. Replace the Drive file id and the hash with yours.
  - `unpin_chrome_open_edge.json`, `add_tiles_*`, `remove_tiles_*`, `remove_setup_file.json`.

## What went wrong in December

- **Parallel lanes.** Nine at once worked. About eleven broke every desktop connection.
- **Someone else on the VM.** Opening a lane on a VM that a person is using fails with "conflicts with another connection", or takes their session over. Ask before you connect.
- **Idle labs.** A lab stops itself after sitting idle with nobody connected, and `lane.py` starts it again. After a fresh boot Edge opens by itself about a minute later and can take the keyboard.
- **Edge tile row.** It sits at y=307 on some VMs and y=354 on others, and the Add dialog moves with it. That is why there are two versions of each tile file.
- **Removing tiles.** The "removed, Undo" message covers the Remove menu for about seven seconds, so wait eight seconds between removals.
- **Sponsored tiles.** They return after every reload until "Show promoted links" is off (`promo.sh`).
- **Stale new-tab page.** The page is preloaded, so a tab opened right after a tile change shows the old tiles. Open a second one.
- **Google phone check.** Sign-in from a new VM triggers "Verify it's you", and Google blocks a phone number after about three uses. Ask the Workspace admin to switch the check off for the accounts before you start.
- **One code at a time.** Two one-time codes requested together got entered on the wrong VMs.
- **claude.ai puzzle.** The login page shows a human-verification puzzle. A person has to do that sign-in.
- **Stop and start scripts.** They can hang after the last result is written. Read `runs/stop-<id>/results.jsonl` or `runs/start-<id>/results.jsonl` and end the process.
- **Typing commands.** Mac to VM clipboard does not work, so commands are typed. Avoid single quotes inside a `type` action sent through `lanes.sh`, and keep each command short.
