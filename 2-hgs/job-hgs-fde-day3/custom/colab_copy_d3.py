"""HGS job, Day 3 custom step: make this account's own copy of Single_Agent_Systems_Demo.ipynb (Colab > Copy to Drive), rename it
and save it. Leaves the renamed copy open in the active tab so the engine can turn its address into the Edge shortcut.

Replace job: the engine's own Edge prep removes every old tile (Day 1 folder tile, Day 2 Colab tile), then the recipe adds the
Learner Shared folder tile and this step's Day 3 tile. The Day 2 copies stay in each learner's Drive; only the Edge tile goes.
This step opens the notebook by its Drive file id (the same id for every account) instead of walking through Drive.
State keys are d3_* so the old Day 2 job's copy_done is never touched.
Gate references (refs/): colab_orig (Copy to Drive button, shared with Day 2), colab_copy_d3 and colab_renamed_d3 (title area).
"""
from PIL import ImageStat

from vmsetup.core import B_RESTORE, crop, note_gate_fail

B_COLAB_BTN = (400, 150, 540, 180)       # "Copy to Drive" button
B_COPY_TITLE = (70, 88, 330, 118)        # notebook title in Colab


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


def prep_any(v):
    clear_colab_banner(v)
    v.clear_zoom()


def rename_copy(v, name):
    clear_colab_banner(v)
    v.click(200, 102)
    v.wait(900)
    v.press("End")
    v.press("Backspace", 60)   # "Copy of Single_Agent_Systems_Demo.ipynb" is 39 characters; Day 2's 30 would leave "Copy of S" behind
    v.type(name)
    v.press("Enter")
    v.wait(2500)
    v.click(800, 102)  # click away so the title box loses its focus ring
    v.wait(1500)
    ok = v.gate("colab_renamed_d3", B_COPY_TITLE, "colab_renamed_d3", thr=6, timeout=15, prep=lambda: prep_any(v))
    if ok:
        # the rename on its own is NOT written to Drive; File > Save commits it
        v.click(90, 130)  # File
        v.wait(1500)
        v.click(105, 634)  # Save
        v.wait(7000)
    return ok


def run(ctx):
    v, st, rec, p = ctx.v, ctx.st, ctx.rec, ctx.params
    name = p["copy_name"]
    prep = lambda: prep_any(v)

    if not v.close_other_tabs():
        ctx.abort("could not reduce Edge to one tab")

    if st.get("d3_copy_done"):
        # an earlier run stopped after making the copy: bring its tab back instead of copying again
        if v.d(B_RESTORE, "restore_bubble") < 8:
            v.click(1235, 201)  # Restore
            v.wait(9000)
        if v.gate("d3_copy_tab_unnamed", B_COPY_TITLE, "colab_copy_d3", thr=6, timeout=30, soft=True, prep=prep):
            if not rename_copy(v, name):
                ctx.abort("could not rename the existing Day 3 copy")
        elif not v.gate("d3_copy_tab_renamed", B_COPY_TITLE, "colab_renamed_d3", thr=6, timeout=5):
            ctx.abort("a Day 3 copy already exists but its tab could not be restored: finish by hand")
        rec["steps"].append("resumed from the existing Day 3 Colab copy")
        return

    v.goto(f"https://colab.research.google.com/drive/{p['original_id']}")
    v.wait(6000)
    if not v.gate("d3_original", B_COLAB_BTN, "colab_orig", thr=8, timeout=45, prep=prep):
        v.shot("fail_d3_original")
        ctx.abort("the Day 3 notebook did not open in Colab with a Copy to Drive button")
    v.shot("03_colab_original_d3")
    v.click(471, 164)  # Copy to Drive
    st["d3_copy_started"] = True
    ctx.save()
    v.need("d3_copy_opened", B_COPY_TITLE, "colab_copy_d3", thr=6, timeout=50, prep=prep)
    st["d3_copy_done"] = True
    ctx.save()
    if not rename_copy(v, name):
        ctx.abort("gate colab_renamed_d3 failed")
    v.shot("04_copy_renamed_d3")
    rec["steps"].append("Day 3 Colab copy made and renamed")


def verify(ctx):
    """The shortcut must open the renamed copy."""
    v = ctx.v
    return v.gate("d3_copy_title_ok", B_COPY_TITLE, "colab_renamed_d3", thr=6, timeout=50, soft=True, prep=lambda: prep_any(v))
