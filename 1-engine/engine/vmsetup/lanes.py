"""Parallel lanes: split the users over child processes (staggered starts), print a ticker, return when all are done.

A python launcher rather than a shell loop: it avoids shell word-splitting surprises and carries the ticker.
Six staggered lanes worked in practice; ten at once made the remote desktops fail to render (ERR_NETWORK_CHANGED).
"""
import json, os, subprocess, sys, time

MAX_LANES = 6


def split(users, lanes):
    lanes = max(1, min(lanes, MAX_LANES, len(users)))
    chunks = [[] for _ in range(lanes)]
    for i, u in enumerate(users):  # round-robin so every lane gets a spread of users
        chunks[i % lanes].append(u)
    return [c for c in chunks if c]


def read_results(run_dir):
    rows = {}
    p = f"{run_dir}/results.jsonl"
    if os.path.exists(p):
        with open(p) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                rows[r["n"]] = r
    return rows


def is_ok(rec):
    if "clean" in rec:  # audit record
        return rec["clean"]
    if "after" in rec:  # stop record
        return not rec["flags"] and str(rec["after"]).startswith("Stop")
    return not rec["flags"] and all(rec["accept"].values())


def ticker_line(users, run_dir, t0):
    rows = read_results(run_dir)
    done = [u for u in users if u in rows]
    ok = [u for u in done if is_ok(rows[u])]
    mins = int((time.time() - t0) / 60)
    flagged = [u for u in done if u not in ok]
    return f"TICKER {len(done)}/{len(users)} done ({len(ok)} ok, {len(flagged)} flagged{': ' + ' '.join(flagged) if flagged else ''}), {len(users) - len(done)} pending, {mins} min elapsed"


def run_children(argv_base, users, lanes, stagger, run_dir, ticker_every=90):
    chunks = split(users, lanes)
    t0 = time.time()
    procs = []
    for i, chunk in enumerate(chunks):
        if i:
            time.sleep(stagger)
        procs.append(subprocess.Popen([sys.executable, "-I", "-m", "vmsetup", *argv_base, "--child", *chunk]))
    print(f"started {len(procs)} lane(s): " + " | ".join(" ".join(c) for c in chunks), flush=True)
    last = time.time()
    try:
        while any(p.poll() is None for p in procs):
            time.sleep(3)
            if time.time() - last >= ticker_every:
                print(ticker_line(users, run_dir, t0), flush=True)
                last = time.time()
    except KeyboardInterrupt:
        # the terminal already sent SIGINT to every lane, whose finally blocks try to stop their labs: give them time, then kill
        print("interrupted: giving the lanes up to 120 s to stop their labs", flush=True)
        t1 = time.time()
        try:
            while time.time() - t1 < 120 and any(p.poll() is None for p in procs):
                time.sleep(2)
        except KeyboardInterrupt:
            pass
        for p in procs:
            if p.poll() is None:
                p.kill()
        raise
    print(ticker_line(users, run_dir, t0), flush=True)
    return [p.returncode for p in procs]
