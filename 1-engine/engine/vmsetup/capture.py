"""Capture from a sample VM: a screenshot to look at, plus a masked reference crop for the checks. Read-only on the VM.

  desktop  saves refs/desktop_<role>.png (only the icon column is kept) and runs/capture/<role>.png (the full screen to look at)
  edge     opens Edge from the icon at --edge-icon, saves the full screenshot, closes Edge again (what the New tab page and favorites bar show)

The lab is started if needed and stopped afterwards. Use the finished VM for role 'final' and an untouched VM for 'before'.
"""
import os

from . import core
from .core import Abort, lab_session, log


def capture_vm(browser, n, pwd, recipe, what, role, box, edge_icon, run_dir):
    rec = {"n": n, "checks": {}, "flags": [], "steps": [], "accept": {}}
    out = os.path.join(core.job_path("runs"), "capture")
    os.makedirs(out, exist_ok=True)
    os.makedirs(core.job_path("refs"), exist_ok=True)
    try:
        with lab_session(browser, n, pwd, recipe, rec, out, run_dir) as (v, lab):
            t0_ok = False
            for _ in range(10):  # a fresh VM may still be loading its taskbar
                if v.taskbar_ready():
                    t0_ok = True
                    break
                v.wait(3000)
            if not t0_ok:
                log(f"  [{n}] WARNING: the taskbar does not look like the engine's reference image. Either the VM is still loading or it is a "
                    f"different Windows image: the built-in coordinates (Edge menus, New tab page) may be off. Look at {out}/ before trusting a run.")
            if what == "desktop":
                v.wait(4000)
                im = v.img()
                path = f"{out}/{role}.png"
                im.save(path)
                ref = core.job_path("refs", f"desktop_{role}.png")
                core.masked_copy(im, [tuple(box)]).save(ref)
                log(f"  [{n}] desktop screenshot: {path}")
                log(f"  [{n}] reference crop saved: {ref} (region {tuple(box)})")
                rec["steps"].append(f"captured desktop as {role}")
            elif what == "edge":
                opened = False
                if not v.edge_visible():
                    v.dbl(*edge_icon)
                    for _ in range(14):
                        v.wait(3000)
                        if v.edge_visible():
                            opened = True
                            break
                    if not opened:
                        raise Abort("Edge did not open from the given icon position")
                v.wait(3500)
                v.click(1256, 105)
                v.clear_infobar()
                v.move(300, 700)
                v.wait(2000)
                path = f"{out}/{role}_edge.png"
                v.img().save(path)
                log(f"  [{n}] Edge screenshot: {path}")
                if opened:
                    v.close_edge()
                rec["steps"].append(f"captured Edge as {role}")
    except Abort as e:
        rec["flags"].append(core.redact(str(e)))
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {core.redact(str(e))[:200]}")
    return rec
