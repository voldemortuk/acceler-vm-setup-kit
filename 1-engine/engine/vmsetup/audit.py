"""Read-only audit: start each lab, look at Edge and the desktop the way a learner would, stop the lab. Changes nothing.

This is the definition of done for a job. The setup script's own OK is not enough (it can claim success on a VM it never reached,
and a desktop icon can come back after a restart), so the audit starts every lab fresh and checks what a learner would see.
Checks that a pixel reference can decide are verdicts; a shortcut without a custom verify() only gets an evidence screenshot,
listed under needs_eyes: somebody has to look at it.
"""
import json

from . import core, recipe as rcp
from .core import Abort, TILE_Y, count_tiles, tile_x, lab_session, open_edge_from_desktop
from .flow import edge_counts


class _AuditCtx:
    def __init__(self, v, n, rec, params, run_dir, recipe):
        self.v, self.n, self.st, self.rec, self.params, self.run_dir, self.recipe = v, n, {}, rec, params, run_dir, recipe
        self.job_dir = core.job_dir()

    def save(self):
        pass

    def abort(self, msg):
        raise Abort(msg)


def audit_vm(browser, n, pwd, recipe, run_dir):
    out = f"{run_dir}/vm{n}"
    rec = {"n": n, "checks": {}, "flags": [], "steps": [], "accept": {}, "obs": {}, "evidence": [], "needs_eyes": [], "see": {}}
    obs = rec["obs"]
    e = recipe["edge"]
    shortcuts = e["shortcuts"]
    base = edge_counts(e)[2]
    total = base + len(shortcuts) + 1
    desktop = recipe.get("desktop")
    try:
        with lab_session(browser, n, pwd, recipe, rec, out, run_dir) as (v, lab):
            obs["lab_before"] = rec.get("obs_lab_before")
            edge_ok = v.edge_visible()
            if not edge_ok:
                if not desktop:
                    rec["flags"].append("Edge is closed and the recipe has no desktop section: Edge not checked")
                else:
                    obs["desktop_before"] = v.desk_state(desktop)
                    try:
                        open_edge_from_desktop(v, desktop, rec)
                        edge_ok = True
                    except Abort as ex:
                        rec["flags"].append(f"Edge not checked: {ex}")
            else:
                obs["desktop_before"] = "Edge already open"
            if edge_ok:
                v.wait(3000)
                v.click(1256, 105)  # Restore pages bubble X, harmless if absent
                v.clear_infobar()
                v.move(300, 700)
                v.wait(2500)
                rec["see"]["edge"] = v.shot("a1_edge")
                obs["tabs_single"] = v.single_tab()
                if e["empty_favorites"]:
                    obs["favorites_empty"] = v.fav_empty()
                obs["tiles"] = count_tiles(v.img())
                obs["tiles_ok"] = obs["tiles"] == total
                if obs["tiles_ok"]:
                    for i, sc in enumerate(shortcuts):
                        if not sc.get("verify_open"):
                            continue
                        v.move(300, 650)
                        v.wait(400)
                        v.click(tile_x(total, base + i), TILE_Y)
                        v.wait(9000)
                        path = v.shot(f"a2_shortcut_{i + 1}")
                        rec["evidence"].append(path)
                        verdict = None
                        if sc.get("prepare"):
                            mod = rcp.load_custom(core.job_dir(), recipe, sc["prepare"])
                            if hasattr(mod, "verify"):
                                verdict = bool(mod.verify(_AuditCtx(v, n, rec, recipe["custom_steps"][sc["prepare"]].get("params", {}), run_dir, recipe)))
                        if verdict is None:
                            rec["needs_eyes"].append(path)
                        else:
                            obs[f"shortcut_{i + 1}_ok"] = verdict
                            rec["see"][f"shortcut_{i + 1}_ok"] = path
                        # leave the tab: back to the New tab page (a site may ask "Leave site?")
                        v.click(19, 60)
                        v.wait(3500)
                        v.dismiss_leave()
                        v.move(300, 700)
                        v.wait(900)
                        if count_tiles(v.img()) != total:
                            v.to_new_tab_page()
                if recipe.get("taskbar"):
                    obs["taskbar_ok_edge_open"] = v.taskbar_state(True) == "after"
                v.close_edge()
                obs["edge_closed"] = not v.edge_visible()
                if recipe.get("taskbar"):
                    v.move(700, 500)
                    v.wait(1500)
                    obs["taskbar_ok_edge_closed"] = v.taskbar_state(False) == "after"
            v.wait(1500)
            if desktop:
                obs["desktop_after"] = v.desk_state(desktop)
                rec["see"]["desktop"] = v.shot("a3_desktop")
    except Abort as ex:
        rec["flags"].append(core.redact(str(ex)))
    except Exception as ex:
        rec["flags"].append(f"exception: {type(ex).__name__}: {core.redact(str(ex))[:200]}")
    obs["lab_after"] = rec.get("lab_after")
    return rec


def verdict(rec):
    """(clean, [failed checks]) for one audit record."""
    o = rec["obs"]
    bad = []
    for k, v in o.items():
        if k in ("tiles", "lab_before", "desktop_before", "desktop_after", "lab_after") or v is True:
            continue
        bad.append(k)
    if "desktop_after" in o and o["desktop_after"] != "final":
        bad.append(f"desktop_after={o['desktop_after']}")
    if not str(o.get("lab_after", "")).startswith("Stop"):
        bad.append(f"lab_after={o.get('lab_after')}")
    for f in rec["flags"]:
        bad.append(f"flag: {f}")
    return (not bad), bad


def line(rec):
    clean, bad = verdict(rec)
    s = f"[{rec['n']}] AUDIT {'CLEAN' if clean else 'NOT CLEAN'}"
    if bad:
        s += " failed=" + "; ".join(bad)
        s += " see=" + ", ".join(sorted(set(rec["see"].values()))) if rec["see"] else ""
    if rec["needs_eyes"]:
        s += " needs_eyes=" + ", ".join(rec["needs_eyes"])
    return s


def worker(browser, users, pwd, recipe, run_dir):
    for n in users:
        rec = audit_vm(browser, n, pwd, recipe, run_dir)
        rec["clean"] = verdict(rec)[0]
        with open(f"{run_dir}/results.jsonl", "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        core.log(line(rec))
