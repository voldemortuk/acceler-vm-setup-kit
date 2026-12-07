"""Recipe file: what one job should leave on every VM. Loading, validation and a plain-text plan for --dry-run / check.

A recipe is JSON in the job folder (recipe.json). Shape (see examples/recipe.example.json):

  name                 job name
  portal               {login_url, user_prefix}        user ids are user_prefix + the number given on the command line
  sample               {final_user, before_user}       the finished VM the user built by hand, and an untouched VM
  edge                 {shortcuts: [...], empty_favorites, close_when_done}
    shortcut           {name, url}                     static address
                       {name, url_from: "current_tab", prepare: "<custom step>", verify_open}
                                                       a custom step leaves the right page open, the engine copies its address
  custom_steps         {"<step>": {file: "custom/<step>.py", params: {...}}}
  desktop              {states: [{name, ref, delete: [[x,y]..], edge_icon: [x,y], box?}], final: {ref, edge_icon},
                        arrange: [[[x0,y0],[x1,y1]]..], after_delete_ref?}
  lanes, stagger_seconds

The password is never part of a recipe: it is read from the environment variable named in portal.password_env (default VM_PASS).
"""
import ast, importlib.util, json, os

from . import core

DEFAULTS = {"lanes": 6, "stagger_seconds": 12}


class RecipeError(Exception):
    pass


def load(job_dir):
    p = os.path.join(job_dir, "recipe.json")
    if not os.path.exists(p):
        raise RecipeError(f"no recipe.json in {job_dir}")
    try:
        with open(p) as fh:
            r = json.load(fh)
    except ValueError as e:
        raise RecipeError(f"recipe.json is not valid JSON: {e}")
    for k, v in DEFAULTS.items():
        r.setdefault(k, v)
    r.setdefault("portal", {})
    r["portal"].setdefault("password_env", "VM_PASS")
    r.setdefault("custom_steps", {})
    r.setdefault("edge", {}).setdefault("shortcuts", [])
    r["edge"].setdefault("empty_favorites", True)
    r["edge"].setdefault("close_when_done", True)
    return r


def load_custom(job_dir, recipe, name):
    spec = recipe["custom_steps"].get(name)
    if not spec:
        raise RecipeError(f"custom step {name!r} is not defined under custom_steps")
    path = os.path.join(job_dir, spec["file"])
    if not os.path.exists(path):
        raise RecipeError(f"custom step file missing: {spec['file']}")
    mod_spec = importlib.util.spec_from_file_location(f"vmsetup_custom_{name}", path)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    if not hasattr(mod, "run"):
        raise RecipeError(f"custom step {name!r} has no run(ctx) function")
    return mod


def check_custom(job_dir, recipe, name):
    """Problem text for a custom step file, or None. Parses the file; it never runs it (check and --dry-run must not execute job code)."""
    spec = recipe["custom_steps"].get(name)
    if not spec:
        return f"custom step {name!r} is not defined under custom_steps"
    path = os.path.join(job_dir, spec["file"])
    if not os.path.exists(path):
        return f"custom step file missing: {spec['file']}"
    try:
        with open(path) as fh:
            tree = ast.parse(fh.read(), filename=path)
    except SyntaxError as e:
        return f"custom step {name!r} has a syntax error: {e}"
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        return f"custom step {name!r} has no top-level run(ctx) function"
    return None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _pt(p):
    return isinstance(p, (list, tuple)) and len(p) == 2 and all(_num(v) for v in p)


def _box(b):
    return isinstance(b, (list, tuple)) and len(b) == 4 and all(_num(v) for v in b)


def validate(job_dir, recipe, need_password=True):
    """List of problems (empty = fine). Checks structure, reference images and custom step files; never touches a VM."""
    errs = []
    portal = recipe["portal"]
    for k in ("login_url", "user_prefix"):
        if not portal.get(k):
            errs.append(f"portal.{k} is missing")
    if "REPLACE" in json.dumps(recipe) or "<YOUR" in json.dumps(recipe):
        errs.append("the recipe still contains a placeholder (REPLACE / <YOUR-...>)")
    shortcuts = recipe["edge"]["shortcuts"]
    seen = set()
    for i, s in enumerate(shortcuts):
        label = f"edge.shortcuts[{i}]"
        if not s.get("name"):
            errs.append(f"{label}: name is missing")
        if s.get("name") in seen:
            errs.append(f"{label}: duplicate name {s.get('name')!r}")
        seen.add(s.get("name"))
        if s.get("url_from") == "current_tab":
            if not s.get("prepare"):
                errs.append(f"{label}: url_from=current_tab needs a 'prepare' custom step")
            else:
                problem = check_custom(job_dir, recipe, s["prepare"])
                if problem:
                    errs.append(f"{label}: {problem}")
        elif not str(s.get("url", "")).startswith(("http://", "https://")):
            errs.append(f"{label}: url must start with http:// or https://")
    e = recipe["edge"]
    if "existing_shortcuts" in e and "keep_existing" in e:
        errs.append("edge: give existing_shortcuts or keep_existing, not both")
    existing = e.get("existing_shortcuts", e.get("keep_existing"))
    if existing is not None and (isinstance(existing, bool) or not isinstance(existing, int) or existing < 0):
        errs.append("edge.existing_shortcuts must be a whole number of shortcut tiles that are there at the start (0 or more)")
        existing = 0
    removals = e.get("remove_existing", [])
    if removals and existing is None:
        errs.append("edge.remove_existing needs edge.existing_shortcuts (how many tiles are there at the start)")
    seen_idx = set()
    for j, r in enumerate(removals):
        idx = r if isinstance(r, int) and not isinstance(r, bool) else (r.get("index") if isinstance(r, dict) else None)
        if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0 or (existing is not None and idx >= existing):
            errs.append(f"edge.remove_existing[{j}] must be an index below existing_shortcuts (or {{index, icon_ref}}), got {r!r}")
            continue
        if idx in seen_idx:
            errs.append(f"edge.remove_existing[{j}]: index {idx} listed twice")
        seen_idx.add(idx)
        if isinstance(r, dict) and r.get("icon_ref") and not core.ref_exists(r["icon_ref"]):
            errs.append(f"edge.remove_existing[{j}]: icon_ref {r['icon_ref']!r} has no image")
    stay = (existing or 0) - len(seen_idx)
    if len(shortcuts) + stay > 6:
        errs.append("more than 6 shortcuts in total: tile positions beyond the 6th are untested")
    tb = recipe.get("taskbar")
    if tb is not None and tb is not True and not isinstance(tb, dict):
        errs.append("taskbar must be true or an object (it pins Edge and unpins Chrome)")
    if tb:
        for name in ("taskbar_chrome_edge_open", "taskbar_edge_only_open", "taskbar_chrome_only_closed", "taskbar_edge_only_closed", "menu_pin_edge", "menu_unpin_chrome"):
            if not core.ref_exists(name):
                errs.append(f"generic reference {name}.png is missing from the engine (reinstall with setup.sh)")
    for k in ("lanes", "stagger_seconds"):
        if isinstance(recipe.get(k), bool) or not isinstance(recipe.get(k), (int, float)):
            errs.append(f"{k} must be a number")
    d = recipe.get("desktop")
    if d:
        enforce = d.get("enforce", True)
        if "final" not in d:
            errs.append("desktop.final is missing")
        else:
            if not core.ref_exists(d["final"].get("ref", "")):
                errs.append(f"desktop.final.ref {d['final'].get('ref')!r} has no image in refs/ (run: vmsetup capture)")
            if not _pt(d["final"].get("edge_icon")):
                errs.append("desktop.final.edge_icon must be [x, y] (where the Edge icon sits in the final layout)")
            if "box" in d["final"] and not _box(d["final"]["box"]):
                errs.append("desktop.final.box must be [x0, y0, x1, y1]")
        for s in d.get("states", []):
            label = f"desktop state {s.get('name')!r}"
            if not core.ref_exists(s.get("ref", "")):
                errs.append(f"{label}: ref {s.get('ref')!r} has no image in refs/")
            if enforce and not s.get("delete") and not d.get("arrange"):
                errs.append(f"{label}: nothing to delete and nothing to arrange")
            if not _pt(s.get("edge_icon")):
                errs.append(f"{label}: edge_icon must be [x, y]")
            for j, p in enumerate(s.get("delete", [])):
                if not _pt(p):
                    errs.append(f"{label}: delete[{j}] must be [x, y], got {p!r}")
            if "box" in s and not _box(s["box"]):
                errs.append(f"{label}: box must be [x0, y0, x1, y1]")
        for j, pair in enumerate(d.get("arrange", [])):
            if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and _pt(pair[0]) and _pt(pair[1])):
                errs.append(f"desktop.arrange[{j}] must be [[x0, y0], [x1, y1]], got {pair!r}")
        if d.get("after_delete_ref") and not core.ref_exists(d["after_delete_ref"]):
            errs.append(f"desktop.after_delete_ref {d['after_delete_ref']!r} has no image in refs/")
        if enforce and not recipe["edge"]["close_when_done"]:
            errs.append("edge.close_when_done=false cannot be combined with a managed desktop section: an open Edge window covers the icons (set desktop.enforce to false to only use the section for the Edge icon)")
    for name in ("edge_ntp", "dialog", "leave_dialog", "restore_bubble", "edge_windowed", "taskbar"):
        if not core.ref_exists(name):
            errs.append(f"generic reference {name}.png is missing from the engine (reinstall with setup.sh)")
    env = recipe["portal"]["password_env"]
    if need_password and not os.environ.get(env):
        errs.append(f"environment variable {env} is not set (the VM password is only ever read from there)")
    return errs


def plan(recipe, users):
    """Human-readable plan, same order the engine runs it."""
    lines = [f"job {recipe.get('name', '?')}: {len(users)} VM(s): {' '.join(users)}"]
    lines.append(f"portal {recipe['portal'].get('login_url')} as {recipe['portal'].get('user_prefix')}<NN>")
    lines.append("per VM: login, start the lab, open the web desktop")
    e = recipe["edge"]
    lines.append("Edge: open from the desktop icon, close other tabs, open the New tab page" + (", delete all favorites" if e["empty_favorites"] else ""))
    existing = e.get("existing_shortcuts", e.get("keep_existing"))
    gone = [r if isinstance(r, int) else r.get("index") for r in e.get("remove_existing", [])]
    if existing is None:
        lines.append("Edge: remove every existing shortcut tile")
    else:
        lines.append(f"Edge: expect {existing} existing shortcut tile(s) (stops if the count differs)"
                     + (f"; remove tile(s) {[g + 1 for g in gone]} after checking their icon" if gone else "; keep them all")
                     + "; new shortcuts go after the ones that stay")
    for i, s in enumerate(e["shortcuts"], 1):
        if s.get("url_from") == "current_tab":
            lines.append(f"Edge shortcut {i}: {s['name']!r}  <- custom step {s['prepare']!r} leaves the page open, its address is copied" + ("; opened again at the end to verify" if s.get("verify_open") else ""))
        else:
            lines.append(f"Edge shortcut {i}: {s['name']!r} -> {s['url']}" + ("; opened again at the end to verify" if s.get("verify_open") else ""))
    if recipe.get("taskbar"):
        lines.append("taskbar: pin Microsoft Edge, unpin Google Chrome (right-click menus, each checked before it is clicked)")
    lines.append("Edge: check one tab, empty favorites" if e["empty_favorites"] else "Edge: check one tab")
    lines.append("Edge: close" if e["close_when_done"] else "Edge: leave open")
    d = recipe.get("desktop")
    if d and not d.get("enforce", True):
        lines.append("desktop: only used to find the Edge icon, not changed")
    elif d:
        for s in d.get("states", []):
            lines.append(f"desktop layout {s['name']!r}: delete {len(s.get('delete', []))} icon(s) at {s.get('delete', [])}")
        if d.get("arrange"):
            lines.append(f"desktop: {len(d['arrange'])} drag(s) to close the gaps; then compare with the final layout")
        lines.append("desktop: a layout that matches nothing is left untouched and flagged")
    else:
        lines.append("desktop: not part of this job")
    lines.append("always: stop the lab at the end (4 attempts), then a stop sweep over every user")
    return lines
