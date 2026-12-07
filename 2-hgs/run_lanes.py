"""Run vmedge.py for many VMs in parallel lanes (one visible Chrome window per lane).

example: VM_PASS=... python -I run_lanes.py --lanes 4 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20
         python -I run_lanes.py --dry-run --lanes 4 05 06 07 08 09 10     (shows the split, touches nothing)

Users are split into contiguous chunks, one chunk per lane. All lanes share one run id, so
their screenshots and results.jsonl land together in runs/<run-id>/. A summary is printed at the end.
Keep your hands off the Chrome windows while it runs: clicks, keystrokes or a resize go into the VM.
"""
import argparse, json, math, os, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("users", nargs="+", help="two-digit user numbers")
    ap.add_argument("--lanes", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--prefix")
    ap.add_argument("--login-url")
    ap.add_argument("--name")
    ap.add_argument("--link")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()

    lanes = max(1, min(a.lanes, len(a.users)))
    size = math.ceil(len(a.users) / lanes)
    chunks = [a.users[i:i + size] for i in range(0, len(a.users), size)]
    run_id = time.strftime("%Y%m%d-%H%M%S")

    fwd = []
    for flag, val in (("--prefix", a.prefix), ("--login-url", a.login_url), ("--name", a.name), ("--link", a.link)):
        if val:
            fwd += [flag, val]
    if a.verify:
        fwd.append("--verify")

    cmds = []
    for i, chunk in enumerate(chunks):
        pos = f"{40 + 100 * i},{40 + 50 * i}"
        cmds.append([sys.executable, "-I", f"{BASE}/vmedge.py", "--run-id", run_id, "--pos", pos, *fwd, *chunk])

    for i, c in enumerate(cmds):
        print(f"lane {i + 1}: users {' '.join(chunks[i])}")
    if a.dry_run:
        print("dry run, nothing started. run id would be", run_id)
        return
    if "VM_PASS" not in os.environ:
        sys.exit("set VM_PASS first, e.g. VM_PASS='...' python -I run_lanes.py ...")

    env = dict(os.environ)
    env.setdefault("SLOW", "60")
    procs = [subprocess.Popen(c, env=env, cwd=BASE) for c in cmds]
    for p in procs:
        p.wait()

    rows = {}
    path = f"{BASE}/runs/{run_id}/results.jsonl"
    if os.path.exists(path):
        for line in open(path):
            r = json.loads(line)
            rows[r["n"]] = r
    print(f"\nSUMMARY (run {run_id})")
    for n in sorted(rows):
        r = rows[n]
        print(f"  {n}: {'OK' if not r['flags'] else 'FLAGGED: ' + '; '.join(r['flags'])} ({r['seconds']}s)")
    missing = [u for u in a.users if u not in rows]
    if missing:
        print("  no result recorded for:", " ".join(missing))


if __name__ == "__main__":
    main()
