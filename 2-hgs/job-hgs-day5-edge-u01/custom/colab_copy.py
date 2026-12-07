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
    "file_xy": [394, 327],   # where the notebook sits in the day's folder (Day 4 has a PDF above it: 394, 375)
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
    v.wait(4000)                             # the copy's page must settle first: keys typed too early went into a code cell (user03)
    before = crop(v.img(), B_COPY_TITLE)
    focused = False
    for _ in range(3):
        v.click(200, 102)
        v.wait(1500)
        if diff(crop(v.img(), B_COPY_TITLE), before) > 1.5:   # the title shows a focus ring / selection once it is being edited
            focused = True
            break
        v.wait(3000)
    if not focused:
        v.shot("fail_title_focus")
        return False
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


def _px(im, x, y):
    s = im.width / 1360.0
    return im.convert("RGB").getpixel((int(x * s), int(y * s)))


def _blue(c):
    return c[2] > 170 and c[0] < 90 and c[2] - c[0] > 100


def _signin_page(im):
    """Google's 'Verify it's you' / password page: a blue Next button on a pale page."""
    return _blue(_px(im, 1050, 522)) and min(_px(im, 300, 680)) > 235 and min(_px(im, 680, 150)) > 235


def signin_if_asked(v, ctx):
    """If the tab shows Google's sign-in page for the remembered account, finish it with the password Edge has saved.
    Returns True when a sign-in was done. Seen 2026-11-30: most VMs had been signed out of Google."""
    if not _signin_page(v.img()):
        return False
    v.shot("signin_0_asked")
    for _ in range(2):                        # 'Verify it's you' (Next), then the password page
        im = v.img()
        if sum(_px(im, 900, 404)) <= 60:      # the 'Saved passwords' popup has a black top edge
            break
        v.click(1080, 522)
        v.wait(8000)
    im = v.img()
    if sum(_px(im, 900, 404)) > 60:
        v.click(900, 378)                     # focus the password field so Edge offers the saved password
        v.wait(3000)
        im = v.img()
    if sum(_px(im, 900, 404)) > 60:
        # no saved password: use the one given for this VM in the GOOGLE_PW environment variable ({"NN": "password"}), never a file
        import json, os
        from vmsetup import core as _core
        pw = json.loads(os.environ.get("GOOGLE_PW", "{}")).get(str(ctx.n))
        if not pw:
            v.shot("fail_signin_no_saved_password")
            ctx.abort("Google is signed out and Edge offered no saved password: sign in by hand")
        _core.register_secret(pw)
        v.click(900, 368)
        v.wait(1500)
        v.type(pw)
        v.wait(800)
        v.press("Enter")
        v.wait(15000)
        if _blue(_px(v.img(), 1006, 318)):   # Edge's 'Save your password?' bubble: Save, so the next sign-in needs no typing
            v.click(1025, 325)
            v.wait(1500)
        ctx.rec["steps"].append("signed in with the supplied Google password")
    else:
        v.click(865, 478)
        v.wait(2500)
        v.click(1080, 522)
        v.wait(15000)
    if _signin_page(v.img()):
        v.shot("fail_signin")
        ctx.abort("Google sign-in did not finish: look at fail_signin.png")
    v.shot("signin_1_done")
    ctx.rec["steps"].append("Google was signed out: signed in again with the saved password")
    return True


def ensure_signed_in(v, ctx):
    """Drive shows a blue 'Sign in' button at the top right when Edge is signed out of Google (40 px lower under an infobar)."""
    v.wait(9000)
    v.clear_infobar()
    v.move(700, 620)
    v.wait(800)
    im = v.img()
    for y in (110, 157):
        if _blue(_px(im, 1260, y)):
            v.click(1292, y)
            v.wait(10000)
            signin_if_asked(v, ctx)
            return
    signin_if_asked(v, ctx)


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
    ensure_signed_in(v, ctx)
    # Go straight to the notebook's Colab address (the original has the same file id for every account). The walk through Drive
    # is skipped on purpose: accounts sort the Learner Shared list and the day's folder differently, so rows are not where a reference says.
    opened = False
    for fid in p["original_ids"]:
        v.goto(f"https://colab.research.google.com/drive/{fid}")
        v.wait(6000)
        if signin_if_asked(v, ctx):          # Colab sends a signed-out account to Google's sign-in page first
            v.wait(6000)
        if v.gate("colab_original", B_COLAB_BTN, p["orig_ref"], thr=8, timeout=45, prep=prep, soft=True):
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
