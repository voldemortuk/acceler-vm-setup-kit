"""vmsetup command line.

  vmsetup check   JOB [users...]      validate recipe.json and print the plan; never touches a VM
  vmsetup capture JOB --user NN ...   screenshot + reference crop from a sample VM (read-only)
  vmsetup run     JOB users... [--lanes N] [--dry-run]
  vmsetup audit   JOB users... [--lanes N]     read-only check of what a learner would see
  vmsetup stop    JOB users...        stop every running lab (never starts one)
  vmsetup status  JOB [--run-id ID]   table of a run's results
  vmsetup session JOB --user NN       open one VM in a visible window for the teach loop;  vmsetup act JOB '<json>' drives it

JOB is a folder holding recipe.json (refs/, state/ and runs/ are created inside it). The VM password is only read from the
environment variable named in the recipe (default VM_PASS), never from a file.
"""
import argparse, json, os, sys, time

from . import __version__, core, lanes, recipe as rcp


def _fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def _load(job):
    job_dir = os.path.abspath(job)
    if not os.path.isdir(job_dir):
        _fail(f"{job_dir} is not a folder")
    core.configure(job_dir)
    try:
        return job_dir, rcp.load(job_dir)
    except rcp.RecipeError as e:
        _fail(str(e))


def _pwd(recipe):
    env = recipe["portal"]["password_env"]
    v = os.environ.get(env)
    if not v:
        _fail(f"set the VM password in the environment variable {env} (it is never read from a file)")
    core.register_secret(v)
    return v


def _browser(p, headed=False):
    try:
        return p.chromium.launch(channel="chrome", headless=not headed)
    except Exception as e:
        _fail(f"could not start Google Chrome through Playwright ({type(e).__name__}). Install Chrome, then rerun setup.sh. Detail: {str(e)[:200]}")


def _run_dir(job_dir, run_id):
    d = os.path.join(job_dir, "runs", run_id)
    os.makedirs(d, exist_ok=True)
    return d


def _print_table(rows, users):
    for u in users:
        r = rows.get(u)
        if not r:
            print(f"  {u}: no result")
            continue
        ok = lanes.is_ok(r)
        extra = "" if ok else "  " + "; ".join(r.get("flags") or [k for k, v in r.get("accept", {}).items() if not v])
        print(f"  {u}: {'OK' if ok else 'FLAGGED'}{extra}")


# a VM that fails with one of these is retried once: they come from a slow portal or VM, and every step can be repeated safely
RETRYABLE = ("Edge did not open", "address bar did not take focus", "did not render", "did not start", "Timeout", "did not open in Colab",
             "could not find the day's folder row", "net::", "ERR_", "could not reduce Edge to one tab", "New tab page did not load")


def _retryable(rec):
    text = " ".join(rec.get("flags", []))
    return bool(text) and any(k in text for k in RETRYABLE)


def _child_exit(a):
    """A lane worker has written its results: leave at once (a browser that hangs while closing held a whole sweep up)."""
    if getattr(a, "child", False):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


def _sweep(job_dir, recipe, users, run_id):
    d = _run_dir(job_dir, f"{run_id}-stop")
    lanes.run_children(["stop", job_dir, "--run-id", f"{run_id}-stop"], users, recipe["lanes"], 0, d, ticker_every=600)
    from . import stop
    rows, still, missing = stop.summary(d, users)
    if still or missing:
        print(f"STOP SWEEP: labs needing a look: {' '.join(still + missing)}")
    else:
        print(f"STOP SWEEP: all {len(users)} lab(s) are Stop - Complete")


def cmd_check(a):
    job_dir, recipe = _load(a.job)
    errs = rcp.validate(job_dir, recipe, need_password=False)
    for line in rcp.plan(recipe, a.users or ["<users>"]):
        print(" ", line)
    if errs:
        print("\nPROBLEMS:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    print("\nrecipe OK")


def cmd_run(a):
    job_dir, recipe = _load(a.job)
    if a.dry_run:
        for line in rcp.plan(recipe, a.users):
            print(" ", line)
        errs = rcp.validate(job_dir, recipe, need_password=False)
        print("\nDRY RUN: nothing was started." + (f" Problems found: {len(errs)}" if errs else " The recipe is valid."))
        for e in errs:
            print("  -", e)
        sys.exit(1 if errs else 0)
    errs = rcp.validate(job_dir, recipe)
    if errs:
        print("recipe problems, nothing started:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    pwd = _pwd(recipe)
    run_id = a.run_id or time.strftime("%Y%m%d-%H%M%S")
    run_dir = _run_dir(job_dir, run_id)
    n_lanes = a.lanes or recipe["lanes"]
    if a.learn:
        if len(a.users) != 1:
            _fail("--learn is for a single-VM trial: give exactly one user")
        core.LEARN["on"] = True
    if not a.child and len(a.users) > 1 and n_lanes > 1:
        try:
            lanes.run_children(["run", job_dir, "--run-id", run_id], a.users, n_lanes, recipe["stagger_seconds"], run_dir)
            rows = lanes.read_results(run_dir)
            print(f"\nSUMMARY (run {run_id})")
            _print_table(rows, a.users)
        finally:
            if not a.no_sweep:  # also on Ctrl-C or an error: the sweep is what guarantees no lab stays running
                _sweep(job_dir, recipe, a.users, run_id)
        print("\nNext: vmsetup audit (read-only) is the definition of done.")
        return
    from playwright.sync_api import sync_playwright
    from . import flow
    try:
        with sync_playwright() as p:
            b = _browser(p, a.headed)
            for n in a.users:
                t0 = time.time()
                rec = flow.run_vm(b, n, pwd, recipe, run_dir)
                if not lanes.is_ok(rec) and _retryable(rec) and not core.aborted(run_dir):
                    print(f"[{n}] first try failed with a transient problem ({'; '.join(rec['flags'])[:120]}), trying once more", flush=True)
                    time.sleep(20)
                    first = rec
                    rec = flow.run_vm(b, n, pwd, recipe, run_dir)
                    rec["steps"] = first["steps"] + ["retry after: " + "; ".join(first["flags"])[:100]] + rec["steps"]
                rec["seconds"] = int(time.time() - t0)
                with open(f"{run_dir}/results.jsonl", "a") as fh:
                    fh.write(json.dumps(rec) + "\n")
                print(f"[{n}] DONE in {rec['seconds']}s {'OK' if lanes.is_ok(rec) else 'FLAGGED'} accept={rec['accept']} flags={rec['flags'] or 'none'}", flush=True)
            b.close()
    finally:
        if not a.child and not a.no_sweep:
            _sweep(job_dir, recipe, a.users, run_id)
    _child_exit(a)


def cmd_audit(a):
    job_dir, recipe = _load(a.job)
    pwd = _pwd(recipe)
    run_id = a.run_id or time.strftime("audit-%Y%m%d-%H%M%S")
    run_dir = _run_dir(job_dir, run_id)
    n_lanes = a.lanes or recipe["lanes"]
    if not a.child and len(a.users) > 1 and n_lanes > 1:
        try:
            lanes.run_children(["audit", job_dir, "--run-id", run_id], a.users, n_lanes, recipe["stagger_seconds"], run_dir)
        except BaseException:
            _sweep(job_dir, recipe, a.users, run_id)  # an interrupted audit may leave labs running
            raise
        rows = lanes.read_results(run_dir)
        clean = [u for u in a.users if u in rows and rows[u]["clean"]]
        print(f"\nAUDIT {len(clean)}/{len(a.users)} clean. Not clean or missing: {' '.join(u for u in a.users if u not in clean) or 'none'}")
        eyes = [(u, p) for u in a.users if u in rows for p in rows[u].get("needs_eyes", [])]
        if eyes:
            print("Evidence that needs a human look (no pixel verdict is possible for these):")
            for u, p in eyes:
                print(f"  [{u}] {p}")
        return
    from playwright.sync_api import sync_playwright
    from . import audit
    with sync_playwright() as p:
        b = _browser(p)
        audit.worker(b, a.users, pwd, recipe, run_dir)
        b.close()
    _child_exit(a)


def cmd_stop(a):
    job_dir, recipe = _load(a.job)
    pwd = _pwd(recipe)
    run_id = a.run_id or time.strftime("stop-%Y%m%d-%H%M%S")
    run_dir = _run_dir(job_dir, run_id)
    n_lanes = a.lanes or recipe["lanes"]
    if not a.child and len(a.users) > 1 and n_lanes > 1:
        lanes.run_children(["stop", job_dir, "--run-id", run_id], a.users, n_lanes, 0, run_dir, ticker_every=600)
        from . import stop
        rows, still, missing = stop.summary(run_dir, a.users)
        for n in sorted(rows):
            r = rows[n]
            print(f"  {n}: {r['action']} ({r['before']} -> {r['after']})" + (f"  FLAGS: {'; '.join(r['flags'])}" if r["flags"] else ""))
        if missing:
            print("  no result recorded for:", " ".join(missing))
        return
    from playwright.sync_api import sync_playwright
    from . import stop
    with sync_playwright() as p:
        b = _browser(p)
        stop.worker(b, a.users, pwd, recipe, run_dir)
        b.close()
    _child_exit(a)


def cmd_capture(a):
    job_dir, recipe = _load(a.job)
    pwd = _pwd(recipe)
    box = tuple(int(v) for v in a.box.split(",")) if a.box else core.B_ICONS
    icon = tuple(int(v) for v in a.edge_icon.split(",")) if a.edge_icon else None
    if a.what == "edge" and not icon:
        _fail("capture --what edge needs --edge-icon X,Y (where the Edge icon sits on that VM's desktop)")
    from playwright.sync_api import sync_playwright
    from . import capture
    run_dir = _run_dir(job_dir, "capture")
    with sync_playwright() as p:
        b = _browser(p)
        rec = capture.capture_vm(b, a.user, pwd, recipe, a.what, a.role, box, icon, run_dir)
        b.close()
    print("flags:", rec["flags"] or "none", "| lab:", rec.get("lab_after"))
    sys.exit(1 if rec["flags"] else 0)


def cmd_status(a):
    job_dir, recipe = _load(a.job)
    runs = os.path.join(job_dir, "runs")
    cands = [d for d in (os.listdir(runs) if os.path.isdir(runs) else []) if os.path.exists(os.path.join(runs, d, "results.jsonl"))]
    rid = a.run_id or max(cands, key=lambda d: os.path.getmtime(os.path.join(runs, d, "results.jsonl")), default=None)
    if not rid:
        _fail("no runs yet")
    rows = lanes.read_results(os.path.join(runs, rid))
    print(f"run {rid}: {len(rows)} result(s)")
    _print_table(rows, sorted(rows))


def cmd_session(a):
    job_dir, recipe = _load(a.job)
    from . import session
    session.run(job_dir, recipe, a.user, _pwd(recipe))


def cmd_act(a):
    job_dir, recipe = _load(a.job)
    from . import act
    act.run(job_dir, a.actions)


def main():
    ap = argparse.ArgumentParser(prog="vmsetup", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"vmsetup {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, users=True, **kw):
        p = sub.add_parser(name, **kw)
        p.add_argument("job", help="job folder (holds recipe.json)")
        if users:
            p.add_argument("users", nargs="*" if name == "check" else "+", help="user numbers, e.g. 04 05 06")
        p.set_defaults(fn=fn)
        return p

    add("check", cmd_check, help="validate the recipe, print the plan")
    p = add("run", cmd_run, help="set up VMs")
    p.add_argument("--lanes", type=int, default=0)
    p.add_argument("--run-id")
    p.add_argument("--dry-run", action="store_true", help="validate and print the plan, start nothing")
    p.add_argument("--no-sweep", action="store_true", help="skip the final stop sweep (not recommended)")
    p.add_argument("--headed", action="store_true", help="show the browser window (single-VM or --lanes 1 runs) so you can watch")
    p.add_argument("--learn", action="store_true", help="single-VM trial: a gate with no reference image learns it from the settled screen (check the learned_*.png files)")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    p = add("audit", cmd_audit, help="read-only check of the final state")
    p.add_argument("--lanes", type=int, default=0)
    p.add_argument("--run-id")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    p = add("stop", cmd_stop, help="stop running labs")
    p.add_argument("--lanes", type=int, default=0)
    p.add_argument("--run-id")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    p = add("capture", cmd_capture, users=False, help="screenshot + reference crop from a sample VM")
    p.add_argument("--user", required=True)
    p.add_argument("--what", choices=["desktop", "edge"], default="desktop")
    p.add_argument("--role", required=True, help="name of this capture, e.g. final, before, before_extra")
    p.add_argument("--box", help="x0,y0,x1,y1 region kept in the reference crop (default: the desktop icon column)")
    p.add_argument("--edge-icon", help="X,Y of the Edge icon (capture --what edge)")
    p = add("status", cmd_status, users=False, help="results table of a run")
    p.add_argument("--run-id")
    p = add("session", cmd_session, users=False, help="open one VM for the teach loop")
    p.add_argument("--user", required=True)
    p = sub.add_parser("act", help="run actions on the open session")
    p.add_argument("job")
    p.add_argument("actions", help="JSON list of actions")
    p.set_defaults(fn=cmd_act)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
