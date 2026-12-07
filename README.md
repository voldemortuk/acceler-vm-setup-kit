# Acceler VM setup kit

Tooling and notes for preparing Nuvepro CloudLabs Windows VMs for a cohort. It covers the HGS FDE Accelerator (25 VMs, Days 1 to 5), the Policybazaar tool install on the first December VM, and the parallel rollout used for the 17 Policybazaar VMs.

Everything drives the VM through the portal's web desktop with Playwright and the installed Google Chrome. No Claude token is needed to run it.

## What is in here

| Folder | What it is |
|---|---|
| `1-engine/` | The reusable engine (`vmsetup`) and its Claude Code plugin. Start with its `README.md`. |
| `2-hgs/` | The HGS jobs: recipes, custom steps, reference crops, the Day 5 bootstrap script. Start with its `README.md`. |
| `3-policybazaar/` | The December batch: scripts and a runbook of exactly what was installed on the first VM. Start with `RUNBOOK.md`. |
| `4-cohort-rollout/` | **Start here for a new cohort.** Parallel lanes, lab stop and start, a live checklist, and the lessons from the 17-VM December run. |

## What is not in here

- **No passwords.** The VM password and the Google account passwords were never written to a file. Ask the program owner for them and pass them as environment variables (`VM_PASS`, and `GOOGLE_PW` for the Google step).
- **No run output.** Screenshots, logs and per-VM state from past runs were left out because they show learner accounts and client content. The reference crops the engine compares against are included.

## One-time setup on a Mac

1. Install Google Chrome.
2. From `1-engine/`, run `./setup.sh`. It builds `~/.acceler-vm-setup/venv` with the engine and Playwright.
3. Check it: `~/.acceler-vm-setup/venv/bin/vmsetup --version`.

## How a run works

1. Set up one VM by hand, or with the step-by-step session, and get it approved.
2. Describe that end state in a `recipe.json` inside a job folder.
3. `vmsetup run JOB 02 03 04 --lanes 6` repeats it on the other VMs in parallel and stops each lab.
4. `vmsetup audit JOB ...` restarts each lab and checks what a learner would see. A run counts as done only after the audit.

For work the engine has no step for (installing software, typing commands), use the step-by-step pair in `3-policybazaar/`: `session2.py` opens one VM and keeps it open, `act2.py` sends clicks and keystrokes and saves a screenshot.

## Things that changed on the portal (December 2026)

The engine in `1-engine/` has not been patched for these yet. The scripts in `3-policybazaar/` already handle them.

- The portal home page never goes network-idle, so the engine's login step times out. `session2.py` waits for the login form instead.
- The web desktop is now served from `wai.nuvepro.com`. The engine's `act` command looks for `wae.nuvepro.com` and finds no page. `act2.py` matches on `/guacamole/`.
- A newly created lab can show "Lab not started. Please retry." with no Start button until Nuvepro activates it.

## Limits worth knowing before you start

- These VMs are Windows Server 2019 on AWS m5a.large. Docker Desktop and WSL 2 cannot be installed on them. `3-policybazaar/RUNBOOK.md` has the evidence and the options.
- Six parallel lanes is the safe number. Nine worked once; eleven broke every desktop connection.
- A second web desktop connection to the same VM user can take over a session someone else has open.
- The web desktop link contains the VM login. Never paste or bookmark it.
