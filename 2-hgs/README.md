# VM setup automation (Nuvepro CloudLabs Windows VMs)

Built 2026-11-16 for the HGS FDE Accelerator. It logs into a learner VM on Nuvepro CloudLabs with Playwright,
starts the lab, opens the web desktop, and sets up Edge inside the VM: a New tab shortcut to a Drive folder is
added and the old "Day 1 slides" tile is removed. Run on users 05 to 20 (16 VMs) in about 10 minutes using four
parallel windows. Reuse it for another link, another user range or another cohort with the small changes below.

## Update 2026-11-17: the target state changed (v2, taken from user02)

The user set up user02 by hand and asked for every VM to look like it. The earlier setup (sections below) is the v1 state.
Run `stop_labs.py` as the last step of any job: the user wants every lab stopped when the work is done.

**v2 target state**
* Desktop: only Recycle Bin, Visual Studio Code and Microsoft Edge, stacked at the top left (page coords 37,30 / 37,135 / 37,240). Edge closed.
* Edge, one New tab, no favorites (the favorites bar is empty), two shortcuts in this order:
  1. "HGS FDE Accelerator Content Folder" -> `https://drive.google.com/drive/u/0/folders/1quYsT0Oo_dcSPxZ-15k-DMfhe2WL9lMb`
     (Drive "Learner Shared", which holds "Day 1 | HGS FDE Accelerator Program | Agentic Foundations" and "Day 2 | HGS FDE Accelerator Program | RAG").
  2. "Day 2 - Demo | RAG" -> the VM account's own copy of RAG_Demo.ipynb, renamed "Day 2 - RAG_Demo.ipynb"
     (`https://colab.research.google.com/drive/<id of the copy>`, no suffix). Each VM has its own Google account
     (user03 is its own Google ID), so the copy has to be made on every VM and the link differs per VM.
* No Day 1 tiles at all.

**Finding that matters:** the old Day 1 folder link used on users 05 to 20 (`.../folders/1wA0uT_1Kd11G5CWOrvw0ZHqE5M6yamXi`)
now answers "You need access" for the VM's own account. So VMs 05 to 20 carry a broken tile and a Day 1 demo tile, still have the four
desktop shortcuts, and need to be redone to v2. User03 was redone first as the trial and checked by the user; the rest wait for the user to say "do it".

**How the per-VM Colab copy is made** (done by hand-driven steps on user03, not yet scripted)
1. Open the content-folder tile, double-click the folder "Day 2 | ... | RAG" (about 485,375), double-click `RAG_Demo.ipynb` (394,327).
   It opens read-only in Colab ("Changes will not be saved").
2. Click **Copy to Drive** in the toolbar (about 471,164). The copy opens in a new tab as "Copy of RAG_Demo.ipynb".
3. Click the title (200,102), press End, press Backspace 30 times, type `Day 2 - RAG_Demo.ipynb`, press Enter.
4. Get the exact URL: click the address bar (600,60), right-click it, choose Copy (about 660,287), then read the Mac clipboard
   (`act.py` action `clip`). The VM clipboard syncs to the Mac side, which avoids misreading l/I and 0/O from a screenshot.
5. New tab, Add shortcut (722,294 with two tiles), name `Day 2 - Demo | RAG`, Tab, the URL, Add.
6. Remove the old tiles first (hover tile, "..." at tile x + 31, Remove at tile x + 81, y 345; first tile x is 680 - 42.5 x (n - 1) for n tiles
   including Add shortcut), add the content folder first and the Colab tile second so the order matches.
7. Right-click a tab, "Close other tabs" (do the right-click and the menu click in the same run, the menu closes when a script reconnects),
   check the favorites bar is empty, close Edge with its X (1337,20).
8. Verify both links by right-click on the tile, "Copy link" (about tile x + 71, y 436), and compare the clipboard text with the expected string.

**New tools in this folder**
* `session.py <nn>`: opens one VM's web desktop in a visible Chrome window with debug port 9222 and leaves it open (starts the lab if needed).
* `act.py '<json actions>'`: drives that window step by step (click, rclick, dblclick, move, type, press, wait, shot, clip, setclip). It pauses between
  moving the pointer and pressing, restores the 1360x800 viewport if the window was resized, and refuses to click otherwise.
* `stop_labs.py [--lanes N] <nn> ...`: reads each lab's status and stops the running ones, headless, in lanes. It never starts a lab.
  Stop needs no confirmation click. Labs also stop on their own overnight (seen on 02, 03 and 05 to 20).

**New gotchas**
* A click sent with no pause between move and press can miss in the remote desktop: the first attempt typed the link into the Name field.
  Use the Tab key to move from Name to URL.
* Playwright key names are `Backspace`, `Enter`, `Tab`, `End`, `Escape`.
* Resizing the Chrome window by hand changes the page size and the VM screen; `act.py` restores it with `set_viewport_size`.
* The Guacamole clipboard sync works: copy inside the VM, read it with `navigator.clipboard.readText()` on the Mac side.
* Two VMs can share a user: opening a second web desktop for the same Windows user can take over a session open elsewhere.

## Status 2026-11-18: v2 state applied to VMs 04 to 25 (all 22 done, all labs stopped)

Script: `vmv2.py` (one VM, resumable through `state/vmNN.json`, every destructive step gated on a pixel check against `refs/v2/`),
launched in parallel lanes with a shell loop (zsh does not split `$lane`, use `args=(${=lane})`) and staggered starts.
Six lanes worked; ten at once did not (desktops failed to render). `run_lanes.py` / `vmedge.py` are the older v1 tools.
Per-run folders in `runs/v2-*` hold screenshots, `results.jsonl` and an `ABORT` file (written when one gate fails on 3 VMs; delete or use a new run id).
Not touched: user02 (the reference) and user03 (done by hand before the rename fix below: open its "Day 2" shortcut and check the notebook name;
if it reads "Copy of RAG_Demo.ipynb", rename it and use File > Save).

## Audit 2026-11-18 (read-only, `audit.py`) and the two late fixes

`audit.py` starts each lab, checks Edge (one tab, favorites empty, 2 shortcuts, Day 2 shortcut opens "Day 2 - RAG_Demo.ipynb"), the desktop layout, then stops the lab. All 25 VMs pass after a full stop and restart.
* user01 was never set up before this audit (it was not in the first lists). Its Drive showed folders as a grid (the finder now clicks the list-view toggle at 1146,179) and its Colab uses a dark theme, so every light-theme pixel gate failed: the copy, rename, File > Save and shortcut were done by hand. For a dark-theme account either switch Colab to the light theme or run the steps by hand; the audit's "notebook named correctly" check reads false on a dark theme even when it is right, so look at `a2_day2.png`.
* user16 had the extra "Your Chrome - Chrome" desktop shortcut again after the first run (deleted again, stayed gone after a restart).
* user23 and user25 show tile1_icon false only because of the bright wallpaper; the screenshots are right.
* The tab right-click menu puts "Close other tabs" at y=376 when the active tab is a Colab tab (327 on other pages).

**What differed between VMs (each needed a fix in `vmv2.py`)**
* Colab rename only persists after **File > Save** (clicking away or Enter is not enough). Verify by opening the new shortcut from Drive.
* Blue "Colab is now part of Google AI Plans" banner shifts Colab down 52 px: detect by colour, close with its X (1330,106).
* Colab/Edge site zoom of 80%: magnifier icon in the address bar; Edge's zoom bubble closes before a click lands, so use Ctrl+0 followed by a plain Control press (releases the modifier in the VM).
* Drive remembers an open details panel: close it (X at 1264,177). Drive may open `.ipynb` in its own preview: go straight to
  `colab.research.google.com/drive/1TFGrS2TV3ACGh-rBTARmN3A0pYb-jf8V` (the original has the same file id for every account).
* Row order in "Learner Shared" differs (Day 2 first or second): find the row by matching the name crop, not by position.
* Hover tint on a Drive row breaks a pixel check: move the pointer away first. A dropped double-click: click once, press Enter.
* New tab page re-renders a few seconds after loading and wipes an open Add dialog; Edge's autofill "Saved info" popup can cover the Add button
  (click the dialog title first). Bright wallpapers broke "count white tiles": count tiles from the dark "+" glyph of the Add tile instead.
* Edge may open non-maximized (maximize at 993,30), restore old tabs ("Restore pages" bubble) or launch itself a minute or two after the session
  starts and then catches desktop clicks: the desktop step waits until the session is 150 s old and re-checks after every Delete.
* Desktop variants: original, original plus an extra "Your Chrome - Chrome" shortcut (user16), partly cleaned (user13).
* Colab "Leave site?" prompt when a tab is navigated away: click Leave (792,203). Close extra tabs with the tab menu or, as a fallback, each first tab's X.
* Network drops on the Mac (`ERR_NETWORK_CHANGED`) can leave labs running: always finish with `stop_labs.py` over every user.

## Quick start

```
cd "$HOME/Downloads/1. PowerUp/HGS/vm-setup-automation"
PY=~/.fde-gym-pw/bin/python          # venv with playwright + pillow; Google Chrome must be installed

# 1. one VM first, with the persistence check (closes and reopens Edge, opens the new tile)
VM_PASS='<lab password>' $PY -I vmedge.py --verify 05

# 2. look at runs/<run-id>/vm05/b5_after_remove.png and v2_hgs_opened.png, then the rest in lanes
VM_PASS='<lab password>' $PY -I run_lanes.py --lanes 4 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20

# preview the split without touching any VM
$PY -I run_lanes.py --dry-run --lanes 4 06 07 08 09 10
```

Options for both scripts: `--name "<shortcut name>"`, `--link <url>`, `--prefix <login id prefix>`,
`--login-url <portal url>`, `--verify`. The password is read from the `VM_PASS` environment variable and is
never written to a file. Results land in `runs/<run-id>/` (a screenshot per step per VM plus `results.jsonl`).

Keep your hands off the Chrome windows while it runs. Clicks, keystrokes and window resizes go straight into the
VM and change its screen size. The script aborts a VM if the page is not exactly 1360x800.

If a VM is flagged, read the flag, look at `runs/<run-id>/vmNN/` and rerun just that user. The script reads the
current tile layout first, so a rerun on a half-finished VM only does what is missing and never adds a duplicate.

If the venv is missing: `python3 -m venv ~/.fde-gym-pw && ~/.fde-gym-pw/bin/pip install playwright pillow`.
The script drives installed Chrome (`channel="chrome"`), so `playwright install` is not needed.

## What happens per VM

1. Portal login at the CloudLabs company URL: fields `#sl_userName`, `#sl_password`, button `#user_sign_in_button`
   (a plain `button[type=submit]` matches a hidden duplicate first).
2. Dashboard "View Lab", then the Start button (matched as a button named exactly "Start"). If the status
   already reads "Start - Complete" the start is skipped. The script never clicks Stop. Start took about 35 s.
3. "Web desktop" opens a new tab on wae.nuvepro.com (Guacamole RDP, one canvas, no DOM). Clipboard
   permission for that origin is granted up front so Chrome shows no paste prompt.
4. Wait for Edge. If it is not open after 100 s, double-click the Edge desktop icon.
5. Read the New tab layout by comparing the icon centres of the tiles with the user03 references in `refs/`
   (icon art sits on white tiles, so the changing wallpaper does not matter). Three layouts are recognised:
   A = Slides, Demo, Add shortcut. B = Slides, Demo, HGS, Add. C = Demo, HGS, Add (done).
   Anything else is flagged and nothing is changed.
6. Layout A: Add shortcut, type the name and link, Add. Layout B: remove the first tile through its "..." menu.
7. Close Edge (so the profile is saved to disk). With `--verify`: reopen Edge, check the tile persisted,
   open it and screenshot the Drive page.

## Pixel map (page coordinates, viewport 1360x800)

| Thing | x, y |
|---|---|
| Edge close button | 1337, 20 |
| Edge address bar | 540, 60 |
| "Default PDF viewer" infobar, X | 1336, 136 |
| First-run "Got it" popup | 1161, 269 |
| Tiles row y (no infobar) | about 293 |
| 3-tile layout, tile x | 595, 680, 765 (Add shortcut is the last) |
| 4-tile layout, tile x | 552, 638, 723, 808 |
| Add shortcut tile (3-tile layout) | 765, 294 |
| Add dialog: Name field, URL field, Add button | 679,428 / 679,504 / 606,560 |
| Remove first tile: hover, "..." button, Remove | 552,300 / 583,280 / 633,345 |
| Desktop icons (untouched layout) | Recycle Bin 37,30; Chrome 37,135; SQL Server Management Studio 113,135; Adobe Acrobat 37,240; Visual Studio 2022 37,345; VS Code 37,448; Edge 37,552 |

If you change the viewport, every number here shifts. Reference images are cropped using a 2520-px-wide
"displayed" frame, scaled to whatever the real screenshot size is, so they work at 1x or 2x.

## Things that differ between VMs (all seen in this run)

* Edge may be closed, or open on an "Update complete / What's new" page, or open on two or three tabs.
  The script sends the active tab to `edge://newtab` when the layout is not recognised.
* A "Set Microsoft Edge as your default PDF viewer" infobar shifts the tiles down by about 40 px. The script closes
  it, and watches for about 7 s because it can appear late (that late arrival caused the only two flags, VMs 06 and 20).
* Wallpaper and tile labels vary ("Day 1 Slides", "Day 1- slides", "Day1 - slides", and the Demo tile can show as
  "colab.resear..."). Tiles are identified by icon, never by label.
* The first tile is assumed to be the Day 1 slides tile. If a future image orders tiles differently, change
  `remove_first_tile` and the references.

## Tweaking for next time

| Change | What to do |
|---|---|
| Different folder or link | `--name` and `--link` |
| Different users | list the numbers; `--prefix` if the login id pattern changes |
| Different portal or company | `--login-url` |
| Remove a different tile | edit `remove_first_tile` (hover x) and the "after remove" reference |
| New Edge look, new image, new wallpaper policy | redo `refs/`: take page screenshots of one VM in the three layouts (3 tiles, 4 tiles after adding, 3 tiles after removing) and replace `08_desktop.png`, `12_after_add.png`, `19_after_remove.png`; the boxes in `vmedge.py` (`SLOTS3`, `SLOTS4`, `CONTROLS`, `INFO_*`) are in the displayed frame described above |
| More or fewer lanes | `--lanes N` (each lane is a Chrome window; 4 worked fine) |
| Slow motion for watching | `SLOW=250` environment variable (default 60 in lanes, 150 for a single run) |

## Desktop cleanup (not done on 05 to 20, skipped at the user's request)

The wanted end state on user03: delete the Chrome, SQL Server Management Studio, Adobe Acrobat and Visual Studio 2022
desktop shortcuts, leaving Recycle Bin, VS Code and Edge, then drag VS Code and Edge up under the Recycle Bin.
Findings so far:

* A rubber-band drag over the four icons selected nothing through Guacamole (see `old/`).
* A single click selects an icon (highlight plus tooltip) and works without modifier keys.
* Avoid Playwright key chords. A `Control+A` left Ctrl held down in the VM and Ctrl+Shift+A then opened Edge's tab search
  instead of typing. Plain `Delete` is fine.
* Plan: click one icon, press Delete, check by screenshot, repeat for each of the four. Delete goes to the Recycle Bin
  without a prompt. Then mouse-drag VS Code and Edge up (drag with many small moves). `refs/desktop/21_after_delete.png`
  shows the expected state after deletion and `22_icons_now.png` the arrangement after dragging.
* Not built or tested yet. Do it on one VM and review before running it on the rest.

## Gotchas collected

* Do not print the Guacamole web desktop URL. It contains the VM login in its query string, so never bookmark it either.
* Typing into the VM goes through Guacamole key events. Click a field first and type; the New tab search box, if focused with text
  in it, opens a suggestion list that sits over the tiles and swallows clicks (it once ran a stray Bing search).
* A right-click on a New tab tile only gives the generic link menu. Remove is behind the tile's hover "..." button.
* `connect_over_cdp` screenshots of a context created with a fixed viewport can come back at 2x or at a different size
  if the window was resized, so scripts check `window.innerWidth/innerHeight` instead of trusting coordinates blindly.
* Labs stay running after setup and use the learner's allotted hours (75 h each on this image). Stop them from the lab
  panel when no longer needed. The script never stops a lab.
* macOS has no `timeout` command. Playwright from the venv wants a different headless build than the one cached, which is
  why the scripts use installed Chrome.

## Run log

2026-11-16, link `https://drive.google.com/drive/u/0/folders/1wA0uT_1Kd11G5CWOrvw0ZHqE5M6yamXi`, name
"HGS FDE Accelerator Content Folder". User03 was done by hand first (that is where the references come from).
User05 was the pilot (with the reopen check; the tile opens the Drive folder "Day 1 | Agentic Foundations").
Users 06 to 20 ran in four lanes of 3 to 4 VMs, 50 to 190 s per VM. Users 06 and 20 were flagged on the first pass (late
infobar), fixed in the script and rerun, then passed. All 16 VMs (05 to 20) ended OK. Final tile screenshots are in
`evidence/`, the raw results in `evidence/results_2026-11-16.jsonl` (includes the two flagged first attempts).

2026-11-17 smoke test of this project copy on user05 (already finished): the lab had been stopped since the day before,
so the script started it again (35 s), found Edge closed and opened it from the desktop icon, recognised layout C
("already complete") and changed nothing. That also shows the shortcut and the removed tile survive a lab stop and start.
Labs do not stay running indefinitely; expect to see "clicking Start" on VMs that were set up the day before.

Not covered: users 01, 02, 04 and 21 to 25. Persistence after reopening Edge was checked on user05 only.

## Files

* `vmedge.py` the per-VM script (also usable on its own for one or more users)
* `run_lanes.py` parallel launcher with a summary
* `refs/` user03 reference screenshots (Edge states) and `refs/desktop/` desktop states for the future cleanup step
* `evidence/` final tile screenshots per VM, the opened Drive page on user05, results from the run
* `session.py`, `act.py`, `stop_labs.py` the interactive helpers and the stop tool described in the 2026-11-17 update\n* `evidence/v2_target_user02/` and `evidence/v2_user03_done/` screenshots of the v2 state and the steps\n* `old/vmsetup_pilot_with_desktop_steps.py` first pilot with the desktop steps (rubber-band selection, untested drag-up). Paths inside it
  point at a temporary folder, so treat it as a reference only.
* `runs/` output of future runs
