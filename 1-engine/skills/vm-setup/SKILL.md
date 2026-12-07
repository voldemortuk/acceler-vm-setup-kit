---
name: vm-setup
description: "Set up many CloudLabs Windows VMs the same way. Use when the user wants one end state on a batch of VMs (Edge shortcuts, favorites, tabs, desktop icons, per-account steps such as copying a file into each learner's own Drive) and has a finished sample VM. Asks at most five questions, captures the sample VM, writes a recipe.json, runs it across the VMs in parallel lanes, stops every lab and audits the result."
metadata:
  type: workflow
---

# VM setup

The engine is a Python tool called `vmsetup`. It drives each VM's remote desktop by pixels, because the desktop is a single canvas with no page elements to select. Your job in this skill is the part around it: learn the end state from the user and a sample VM, write the recipe the engine reads, run it, and prove the result.

## Before anything

1. Check the engine: `~/.acceler-vm-setup/venv/bin/vmsetup --version` (written `vmsetup` below). If it is missing or older than the plugin version, run the plugin's `setup.sh` (find it with `find ~/.claude/plugins -path '*acceler-vm-setup*' -name setup.sh | head -1`).
2. Pick a job folder, default `~/vm-setup-jobs/<job-name>/`. It holds `recipe.json`, `refs/`, `state/` and `runs/`. It contains screenshots of client content, so it never goes inside a git repo or the plugin folder.
3. The VM password the user gives in chat goes on each command as `VM_PASS='...'`. It is never written to a file, recipe, log or commit.

## 1. Interview (one question round, at most four questions)

Ask only what the sample VM cannot show. Offer defaults from an earlier job's `recipe.json` if one exists in `~/vm-setup-jobs/`.

1. Which VM is the finished sample (set up by hand), and which VM is untouched (for the before layout)?
2. Which VMs get set up, and what are the portal address and user-name prefix?
3. For each Edge shortcut: the name and address. Which of them must be built per account (for example a copy of a file in each learner's own Drive)?
4. Anything the sample does not show, such as an app that must stay open or a file to place? The default is nothing.

The desktop question comes after the capture, as a confirmation (step 2).

## 2. Capture the sample

```
VM_PASS='...' vmsetup capture JOB --user <final> --role final
VM_PASS='...' vmsetup capture JOB --user <before> --role before
VM_PASS='...' vmsetup capture JOB --user <final> --what edge --role sample --edge-icon X,Y
```

Look at the screenshots in `JOB/runs/capture/`. Desktop icons sit in slots 105 px apart at x=37 (a second column at x=113), starting at y=30, then 135, 240, 345, 448, 552. Compare before and final: the icons that disappear are the ones to delete, and the icons that moved are the drags. Show the user that proposal and ask for a yes or a correction.

If a capture prints a taskbar warning, the VM is a different Windows image than the engine's references, and the built-in coordinates may be off. Stop and tell the user before going on.

If some VMs show a variant of the before layout (an extra icon, a partly cleaned desktop), capture each variant under its own role and give it its own state in the recipe.

## 3. Write and check the recipe

Write `JOB/recipe.json`. The shape is in `examples/recipe.example.json` and at the top of `engine/vmsetup/recipe.py`. Then:

```
vmsetup check JOB 04 05 06
```

Show the plan it prints as one block. Nothing touches a VM until the user says go.

## 4. Custom steps

Only a shortcut that needs per-account work needs one. Use the teach loop: `vmsetup session JOB --user NN` opens one VM in a visible window and `vmsetup act JOB '[...]'` drives it. Do the task once on a VM that is not the finished sample, with a screenshot after every action. Save the screens that prove each step as `refs/<name>.png`, then write `JOB/custom/<step>.py` from `examples/custom_step_template.py` with one gate per step. Test it on one scratch VM and stop that lab afterwards.

## 5. Trial, then batch

Run one scratch VM first: `vmsetup run JOB <user>`. Show `runs/<id>/vm<NN>/05_edge_final.png` and `09_desktop_final.png`, and wait for the user's go-ahead. Then the batch, in the background:

```
VM_PASS='...' vmsetup run JOB 04 05 06 ... --lanes 6
```

The engine prints a ticker line (done, flagged, pending, minutes elapsed). A VM takes about five to seven minutes per lane. When the user asks how many are left, read the ticker and give an estimate from the minutes per VM so far.

## 6. Definition of done

The engine's own OK does not count as done. Run `vmsetup audit JOB <all users>`, which starts each lab fresh, checks what a learner would see and stops it again. Done means every VM reads CLEAN and every lab is `Stop - Complete`. Open the screenshots listed under `needs_eyes`, because no pixel verdict exists for them. Report one line per VM that is not clean, with the reason and the screenshot path, and list what you could not verify.

## Rules

- Labs end stopped. The engine stops each lab after its VM and sweeps all users at the end. `vmsetup stop JOB <users>` is the manual sweep. The portal's status text can lag a minute after a stop, so recheck a lab that still reads running.
- Six lanes at most. Ten at once made the remote desktops fail to render.
- A gate that fails on three VMs writes an ABORT file and the other lanes stop. Fix the recipe or the reference, then rerun the same users: the state files resume where each VM stopped.
- A step that must happen once (a copy into Drive) records itself in `ctx.st`, so a rerun does not repeat it.
- Put one job's quirks in its recipe or custom step. Change the engine only for a real engine bug, and then bump the version and the CHANGELOG.
- Accounts differ: dark Colab themes, banners, a different list view, a returning desktop icon. The gates are there to stop a VM that does not look as expected. Do not loosen a threshold to get past one.
- The engine is tied to the Nuvepro CloudLabs portal and to one Windows plus Edge image at 1360x800.
