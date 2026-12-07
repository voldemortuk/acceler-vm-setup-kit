"""Custom step template: per-account work that the built-in steps cannot do (for example copying a file into each learner's
own Drive). Copy this file to <job>/custom/<step>.py and register it under custom_steps in recipe.json.

Contract
  run(ctx)      Leave the page whose address should become the Edge shortcut open in the ACTIVE tab, then return.
                The engine copies that address, opens the New tab page and adds the shortcut. Raise ctx.abort("why") when
                something is not as expected: that VM is flagged, its lab is still stopped, the other VMs carry on.
  verify(ctx)   Optional. Called by the engine and by `vmsetup audit` after the shortcut was clicked; return True when the page
                that opened is the right one (use a reference crop). Without it the audit only saves a screenshot for a human.

ctx
  ctx.v         screen helper: click, rclick, dbl, type, press (single keys only), drag, move, wait, img, shot, goto(url),
                gate(tag, box, ref, thr, timeout, soft), need(...), d(box, ref), dismiss_leave(), clear_zoom(), open_item(...)
  ctx.st        per-VM progress dict, saved with ctx.save(); use it so a rerun does not repeat a step that must run once
                (a second "Copy to Drive" would make a second copy)
  ctx.params    the "params" object from recipe.json
  ctx.rec       result record: ctx.rec["steps"].append("what I did"), ctx.rec["flags"].append("a problem")

How to write a step (the teach loop)
  1. vmsetup session JOB --user NN   opens one VM in a visible window;  vmsetup act JOB '[["click",x,y],["shot","a"]]' drives it.
  2. Do the task once on a VM that is NOT the finished reference, taking a screenshot after every action.
  3. Save the screens that prove a step worked as refs/<name>.png (full 1360x800 screenshot; only the region you compare is read).
  4. Write run() with one gate per step, so a changed page stops the VM instead of letting the script click blind.
  Remote-desktop rules learned the hard way: pause after moving the pointer before a click (ctx.v.click does), never press a chord
  such as Control+A, expect banners and per-account layout differences, and have every account's own copy, never a shared one.
"""
from vmsetup.core import B_LEAVE  # region constants and helpers are importable from vmsetup.core

REGION_TITLE = (70, 88, 330, 118)   # example: the notebook title area of a web page, in page pixels (viewport 1360x800)


def run(ctx):
    v = ctx.v
    if ctx.st.get("copy_done"):
        return  # an earlier run already did the one-time part; only leave the page open again
    v.goto(ctx.params["source_url"])
    v.wait(6000)
    ctx.v.need("source_opened", REGION_TITLE, "source_title", thr=8, timeout=40)  # refs/source_title.png taken from a good VM
    # ... click "Make a copy", rename it, save it; gate after each step ...
    ctx.st["copy_done"] = True
    ctx.save()
    ctx.rec["steps"].append("copy made")


def verify(ctx):
    return ctx.v.gate("copy_title_ok", REGION_TITLE, "copy_title", thr=6, timeout=45, soft=True)
