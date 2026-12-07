"""The setup flow for one VM: Edge (shortcuts, favorites, tabs), then the desktop (delete icons, arrange), lab stopped at the end.

Every destructive step is gated on a pixel check against a reference image; a failed gate stops that VM (its lab is still
stopped) and is reported. A per-VM progress file in the job's state/ folder lets a rerun continue where it stopped, but it
never overrides what the screen shows: the desktop is re-checked on every run and the Edge progress is tied to the recipe.
"""
import hashlib, json, time

from . import core, recipe as rcp
from .core import Abort, B_ICONS, TILE_Y, count_tiles, tile_x, load_state, save_state, aborted, clip_lock, lab_session, open_edge_from_desktop

EDGE_KEYS = ("edge_done", "edge_prepped", "shortcuts_done")


class Ctx:
    """What a custom step receives. run(ctx) must leave the page whose address becomes the shortcut open in the active tab."""

    def __init__(self, v, n, st, rec, params, run_dir, recipe):
        self.v, self.n, self.st, self.rec, self.params, self.run_dir, self.recipe = v, n, st, rec, params, run_dir, recipe
        self.job_dir = core.job_dir()

    def save(self):
        save_state(self.n, self.st)

    def abort(self, msg):
        raise Abort(msg)


def _ctx(v, n, st, rec, run_dir, recipe, step):
    return Ctx(v, n, st, rec, recipe["custom_steps"][step].get("params", {}), run_dir, recipe)


def edge_counts(e):
    """(tiles expected at the start or None, [(index, icon_ref|None)] to remove, tiles that stay) for the recipe's edge section."""
    existing = e.get("existing_shortcuts", e.get("keep_existing"))  # None: replace every shortcut
    removals = [(r, None) if isinstance(r, int) else (r["index"], r.get("icon_ref")) for r in e.get("remove_existing", [])]
    base = 0 if existing is None else existing - len(removals)
    return existing, removals, base


def recipe_fingerprint(recipe):
    """Identifies what the Edge part of a recipe asks for; the Edge progress in a state file is only valid for the same fingerprint."""
    blob = json.dumps({"edge": recipe["edge"], "custom": recipe.get("custom_steps", {}), "taskbar": recipe.get("taskbar")}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:12]


def reset_stale_edge_state(st, recipe, rec):
    fp = recipe_fingerprint(recipe)
    if st.get("edge_fp") != fp:
        if any(k in st for k in EDGE_KEYS):
            rec["steps"].append("recipe changed (or progress file without a fingerprint): Edge progress reset")
        for k in EDGE_KEYS:
            st.pop(k, None)
        st["edge_fp"] = fp


def edge_phase(v, n, st, recipe, rec, run_dir):
    e = recipe["edge"]
    shortcuts = e["shortcuts"]
    existing, removals, base = edge_counts(e)  # existing None: replace every shortcut; N: N tiles are there, some may be removed, new ones go after
    desktop = recipe.get("desktop")
    if not v.edge_visible():
        if not desktop:
            raise Abort("Edge is closed and the recipe has no desktop section that says where its icon is")
        open_edge_from_desktop(v, desktop, rec)
    v.wait(2500)
    v.shot("01_edge")
    done = st.setdefault("shortcuts_done", [])

    if not st.get("edge_prepped"):
        if not v.close_other_tabs():
            raise Abort("could not reduce Edge to one tab")
        v.to_new_tab_page()
        if count_tiles(v.img()) < 1:
            v.to_new_tab_page()
        if count_tiles(v.img()) < 1:
            raise Abort("New tab page did not load")
        if e["empty_favorites"] and not v.clear_favorites():
            rec["flags"].append("favorites bar not empty")
        if existing is None:
            if v.reduce_tiles() != 1:
                raise Abort("could not remove the old shortcuts")
        else:
            have = count_tiles(v.img()) - 1
            if removals and have == existing - len(removals):
                rec["steps"].append("the shortcut(s) to remove were already gone (an earlier run did it)")
                removals = []
            elif have != existing:
                v.shot("fail_existing_tiles")
                raise Abort(f"expected {existing} existing shortcut(s) on the New tab page, found {have}")
            for idx, icon_ref in sorted(removals, reverse=True):  # highest first, so the lower indexes stay valid
                if icon_ref and not v.tile_is(idx, icon_ref):
                    v.shot("fail_tile_to_remove")
                    raise Abort(f"tile {idx + 1} is not the shortcut meant for removal (its icon differs): nothing more was removed")
                if not v.remove_tile(idx):
                    v.shot("fail_remove_tile")
                    raise Abort(f"could not remove tile {idx + 1}")
                rec["steps"].append(f"removed existing shortcut tile {idx + 1}")
        st["edge_prepped"] = True
        save_state(n, st)
        v.shot("02_prepped")

    for i, sc in enumerate(shortcuts):
        if sc["name"] in done:
            continue
        if aborted(run_dir):
            raise Abort("run aborted")
        idx = base + i  # position of this shortcut among all tiles
        if sc.get("url_from") == "current_tab":
            mod = rcp.load_custom(core.job_dir(), recipe, sc["prepare"])
            mod.run(_ctx(v, n, st, rec, run_dir, recipe, sc["prepare"]))
            with clip_lock():  # copy then paste must not interleave with another lane
                v.copy_current_url()
                v.to_new_tab_page()
                if count_tiles(v.img()) != idx + 1:
                    v.shot(f"fail_tiles_before_shortcut_{i + 1}")
                    raise Abort(f"New tab page shows {count_tiles(v.img())} tiles, expected {idx + 1} before adding shortcut {i + 1}")
                ok = v.add_tile(sc["name"], paste=True)
        else:
            if count_tiles(v.img()) != idx + 1:
                v.to_new_tab_page()
            if count_tiles(v.img()) != idx + 1:
                raise Abort(f"New tab page shows {count_tiles(v.img())} tiles, expected {idx + 1} before adding shortcut {i + 1}")
            ok = v.add_tile(sc["name"], url=sc["url"])
        if not ok:
            raise Abort(f"shortcut {sc['name']!r} was not added")
        done.append(sc["name"])
        save_state(n, st)
        v.shot(f"03_shortcut_{i + 1}")
        rec["steps"].append(f"shortcut {sc['name']!r} added")

    # ---- verify, tidy up, close Edge
    total = base + len(shortcuts) + 1
    if count_tiles(v.img()) != total:
        v.to_new_tab_page()
    for i, sc in enumerate(shortcuts):
        if not sc.get("verify_open"):
            continue
        v.move(300, 650)
        v.wait(400)
        v.click(tile_x(total, base + i), TILE_Y)
        v.wait(9000)
        rec.setdefault("evidence", []).append(v.shot(f"04_verify_{i + 1}"))
        if sc.get("prepare"):
            mod = rcp.load_custom(core.job_dir(), recipe, sc["prepare"])
            if hasattr(mod, "verify"):
                rec["accept"][f"shortcut_{i + 1}_opens_right_page"] = bool(mod.verify(_ctx(v, n, st, rec, run_dir, recipe, sc["prepare"])))
        v.click(19, 60)  # back to the New tab page
        v.wait(3500)
        v.dismiss_leave()
        v.move(300, 700)
        v.wait(900)
        if count_tiles(v.img()) != total:
            v.to_new_tab_page()
    if not v.close_other_tabs():
        rec["flags"].append("more than one tab left")
    rec["accept"]["single_tab"] = v.single_tab()
    if e["empty_favorites"]:
        rec["accept"]["favorites_empty"] = v.fav_empty()
    rec["accept"]["tile_count"] = count_tiles(v.img()) == total
    if recipe.get("taskbar"):
        state = v.fix_taskbar()
        rec["accept"]["taskbar_fixed"] = state == "after"
    v.shot("05_edge_final")
    if not all(rec["accept"].values()):
        rec["flags"].append("acceptance checks failed: " + ", ".join(k for k, ok in rec["accept"].items() if not ok))
    if e["close_when_done"]:
        v.close_edge()
        if v.edge_visible():
            raise Abort("Edge did not close")
        if recipe.get("taskbar"):
            v.move(700, 500)
            v.wait(1500)
            rec["accept"]["taskbar_pinned_after_close"] = v.taskbar_state(False) == "after"
            if not rec["accept"]["taskbar_pinned_after_close"]:
                rec["flags"].append("taskbar does not show Edge pinned and Chrome gone after closing Edge")
    st["edge_done"] = True
    save_state(n, st)
    rec["steps"].append("Edge finished")


def desktop_phase(v, n, st, desktop, rec, run_dir):
    # Edge sometimes launches itself a minute or two after the session starts and would then catch our clicks
    while time.time() - v.t_session < 150:
        v.wait(4000)
        if v.edge_visible():
            v.close_edge()
    if v.edge_visible():
        v.close_edge()
    ds = v.desk_state(desktop)
    v.shot("07_desktop_before")
    if ds == "final":
        st["desktop_done"] = True
        save_state(n, st)
        rec["steps"].append("desktop already in the target layout")
        return
    state = next((s for s in desktop.get("states", []) if s["name"] == ds), None)
    if state is None:
        rec["flags"].append("desktop layout unknown, left untouched")
        return
    points = state.get("delete", [])
    if not all(rcp._pt(p) for p in points) or not all(isinstance(a, (list, tuple)) and len(a) == 2 and rcp._pt(a[0]) and rcp._pt(a[1])
                                                      for a in desktop.get("arrange", [])):
        raise Abort("desktop delete/arrange points are malformed: nothing was clicked")  # check everything before the first Delete
    for (x, y) in points:
        if v.edge_visible():
            raise Abort("Edge window is up, refusing to press Delete")
        v.click(x, y)
        v.wait(700)
        if v.edge_visible():
            raise Abort("Edge window appeared, refusing to press Delete")
        v.press("Delete")
        v.wait(1800)
        if v.edge_visible():
            raise Abort("Edge window appeared during the desktop step")
    v.move(700, 500)
    v.wait(700)
    v.shot("08_after_delete")
    if desktop.get("after_delete_ref") and not v.gate("desk_after_delete", B_ICONS, desktop["after_delete_ref"], thr=8):
        raise Abort("desktop after deleting the icons does not match the expected layout")
    for (a, b) in desktop.get("arrange", []):
        v.drag(a[0], a[1], b[0], b[1])
    v.click(700, 500)
    v.wait(900)
    v.shot("09_desktop_final")
    f = desktop["final"]
    if v.gate("desk_final", tuple(f.get("box", B_ICONS)), f["ref"], thr=8):
        st["desktop_done"] = True
        save_state(n, st)
        rec["steps"].append("desktop cleaned and arranged")
    else:
        rec["flags"].append("desktop final layout does not match")


def run_vm(browser, n, pwd, recipe, run_dir):
    out = f"{run_dir}/vm{n}"
    rec = {"n": n, "checks": {}, "flags": [], "steps": [], "accept": {}}
    st = load_state(n)
    reset_stale_edge_state(st, recipe, rec)
    desktop = recipe.get("desktop")
    manage_desktop = bool(desktop) and desktop.get("enforce", True)
    try:
        if aborted(run_dir):
            raise Abort("run aborted before start (a failed gate wrote an ABORT file into this run folder; start again with a new --run-id)")
        with lab_session(browser, n, pwd, recipe, rec, out, run_dir) as (v, lab):
            if not st.get("edge_done"):
                edge_phase(v, n, st, recipe, rec, run_dir)
            if manage_desktop and not aborted(run_dir):
                if st.get("desktop_done"):
                    # a progress file only says the work was done once: a desktop can change after a restart, so look at the screen
                    if v.edge_visible():
                        v.close_edge()
                    if v.desk_state(desktop) == "final":
                        rec["steps"].append("desktop confirmed in the target layout")
                    else:
                        st["desktop_done"] = False
                        save_state(n, st)
                if not st.get("desktop_done"):
                    desktop_phase(v, n, st, desktop, rec, run_dir)
                rec["accept"]["desktop_final"] = bool(st.get("desktop_done"))
    except Abort as e:
        rec["flags"].append(core.redact(str(e)))
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {core.redact(str(e))[:200]}")
    rec["accept"]["lab_stopped"] = str(rec.get("lab_after", "")).startswith("Stop")
    return rec
