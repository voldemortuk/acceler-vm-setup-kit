"""HGS job, custom step: make this account's own copy of a notebook (Drive > Learner Shared > the day's folder > Colab > Copy to Drive),
rename it and save it. Leaves the renamed copy open in the active tab so the engine can turn its address into the Edge shortcut.

One file serves every course day. What differs per day (which folder row, which notebook, which names) comes from the recipe's params;
the defaults below are the Day 2 values. Every step is gated on a reference image taken from a good VM.
"""
import time

from PIL import ImageStat

from vmsetup.core import B_RESTORE, TILE_Y, count_tiles, crop, diff, log, note_gate_fail, refimg, tile_x

B_FILE = (330, 312, 560, 342)            # the file name in the day's folder
B_COLAB_BTN = (400, 150, 540, 180)       # "Copy to Drive" button
B_COPY_TITLE = (70, 88, 330, 118)        # notebook title in Colab
B_DRIVE_PANEL = (1020, 268, 1280, 296)   # "Details | Activity" tabs of Drive's right-hand details panel
B_HDR_TOGGLE = (1300, 95, 1345, 121)     # Colab's show-header toggle when the header (title and menus) is collapsed

DEFAULTS = {
    "copy_name": "Day 2 - RAG_Demo.ipynb",
    "original_ids": [],
    "folder_row_ref": "learner_shared", "folder_row_ref_box": [340, 360, 720, 390], "folder_row_candidates": [312, 360],
    "folder_ref": "day2_folder",
    "orig_ref": "colab_orig",
    "copy_ref": "colab_copy",
    "renamed_ref": "colab_renamed",
    "renamed_ref_dark": "colab_renamed_dark",
    "backspaces": 60,
}


def P(ctx):
    p = dict(DEFAULTS)
    p.update(ctx.params)
    return p


def clear_drive_panel(v):
    """Drive may remember an open details panel, which changes the layout: close it."""
    for _ in range(2):
        if v.d(B_DRIVE_PANEL, "drive_panel") < 8:
            v.click(1264, 177)
            v.wait(1500)
        else:
            return


def colab_banner(v):
    """Some accounts get a blue 'Colab is now part of Google AI Plans' banner that pushes the page down about 52 px."""
    r, g, b = ImageStat.Stat(crop(v.img(), (800, 92, 1100, 118))).mean[:3]
    return b - r > 20 and b > 235


def clear_colab_banner(v):
    for _ in range(3):
        if not colab_banner(v):
            return
        v.click(1330, 106)
        v.wait(1500)


def expand_colab_header(v):
    """Some accounts keep Colab's header (title, menus, Copy to Drive) collapsed; the toggle sits at the top right. Expand it."""
    for _ in range(2):
        if v.d(B_HDR_TOGGLE, "colab_header_collapsed") < 8:
            v.click(1322, 108)
            v.wait(2000)
        else:
            return


def prep_any(v):
    expand_colab_header(v)
    clear_drive_panel(v)
    clear_colab_banner(v)
    v.clear_zoom()


def rename_copy(v, p):
    expand_colab_header(v)
    clear_colab_banner(v)
    v.click(200, 102)
    v.wait(900)
    v.press("End")
    v.press("Backspace", p["backspaces"])
    v.type(p["copy_name"])
    v.press("Enter")
    v.wait(2500)
    v.click(900, 102)  # click away so the title box loses its focus ring
    v.wait(1500)
    ok = v.gate("colab_renamed", B_COPY_TITLE, p["renamed_ref"], thr=6, timeout=15, prep=lambda: prep_any(v))
    if ok:
        # the rename on its own is NOT written to Drive; File > Save commits it
        v.click(90, 130)  # File
        v.wait(1500)
        v.click(105, 634)  # Save
        v.wait(7000)
    return ok


def find_folder_row(v, p, timeout=40):
    """y of this day's folder row in the Learner Shared list (the row order differs between accounts), or None."""
    box = tuple(p["folder_row_ref_box"])
    ref = crop(refimg(p["folder_row_ref"]), box)
    t0 = time.time()
    tried_list = False
    while True:
        im = v.img()
        cands = [(diff(crop(im, (box[0], y0, box[2], y0 + (box[3] - box[1]))), ref), y0 + 15) for y0 in p["folder_row_candidates"]]
        best = min(cands)
        if best[0] < 6:
            v.rec["checks"]["folder_row"] = round(best[0], 1)
            log(f"  [{v.rec['n']}] folder row at y={best[1]} ({best[0]:.1f})")
            return best[1]
        if not tried_list and time.time() - t0 > 8:
            tried_list = True  # this account's Drive shows folders as a grid: switch to the list view the references use
            v.click(1146, 179)
            v.wait(2500)
            v.move(900, 600)
            continue
        if time.time() - t0 > timeout:
            v.shot("fail_folder_row")
            note_gate_fail(v.run_dir, "folder_row")
            return None
        v.wait(2000)


def run(ctx):
    v, st, rec = ctx.v, ctx.st, ctx.rec
    p = P(ctx)
    prep = lambda: prep_any(v)

    if st.get("copy_done"):
        # an earlier run stopped after making the copy: bring its tab back instead of copying again
        if v.d(B_RESTORE, "restore_bubble") < 8:
            v.click(1235, 201)  # Restore
            v.wait(9000)
        if v.gate("copy_tab_unnamed", B_COPY_TITLE, p["copy_ref"], thr=6, timeout=30, soft=True, prep=prep):
            if not rename_copy(v, p):  # the earlier rename was lost when that lab was stopped
                ctx.abort("could not rename the existing copy")
        elif not v.gate("copy_tab_renamed", B_COPY_TITLE, p["renamed_ref"], thr=6, timeout=5):
            ctx.abort("a copy already exists but its tab could not be restored: finish by hand")
        rec["steps"].append("resumed from the existing Colab copy")
        return

    # the New tab page shows the first shortcut (the Learner Shared folder): open it
    n = count_tiles(v.img())
    v.move(300, 650)
    v.wait(400)
    v.click(tile_x(n, 0), TILE_Y)
    row = find_folder_row(v, p, timeout=45)
    if row is None:
        ctx.abort("could not find the day's folder row in Learner Shared")
    if not v.open_item(485, row, "day_folder", B_FILE, p["folder_ref"], 6, 30, prep=lambda: clear_drive_panel(v)):
        ctx.abort("the day's folder did not open")
    if not v.open_item(394, 327, "colab_original", B_COLAB_BTN, p["orig_ref"], 8, 45, prep=prep, final_soft=True):
        # Drive opened its own preview or nothing: go straight to the notebook's Colab address
        opened = False
        for fid in p["original_ids"]:
            v.goto(f"https://colab.research.google.com/drive/{fid}")
            v.wait(6000)
            if v.gate("colab_original", B_COLAB_BTN, p["orig_ref"], thr=8, timeout=40, prep=prep, soft=True):
                opened = True
                rec["steps"].append("opened the original notebook by its Colab address")
                break
        if not opened:
            v.shot("fail_colab_original")
            note_gate_fail(ctx.run_dir, "colab_original")
            ctx.abort("the original notebook did not open in Colab")
    v.shot("03_colab_original")
    v.click(471, 164)  # Copy to Drive
    st["copy_started"] = True
    ctx.save()
    v.need("colab_copy_opened", B_COPY_TITLE, p["copy_ref"], thr=6, timeout=50, prep=prep)
    st["copy_done"] = True
    ctx.save()
    if not rename_copy(v, p):
        ctx.abort("gate colab_renamed failed")
    v.shot("04_copy_renamed")
    rec["steps"].append("Colab copy made and renamed")


def verify(ctx):
    """The shortcut must open the renamed copy. Accounts with a dark Colab theme have their own reference (when one exists)."""
    v, p = ctx.v, P(ctx)
    prep = lambda: prep_any(v)
    ok = v.gate("copy_title_ok", B_COPY_TITLE, p["renamed_ref"], thr=6, timeout=50, soft=True, prep=prep)
    if not ok and p.get("renamed_ref_dark"):
        ok = v.gate("copy_title_ok_dark", B_COPY_TITLE, p["renamed_ref_dark"], thr=6, timeout=5, soft=True)
    return ok
