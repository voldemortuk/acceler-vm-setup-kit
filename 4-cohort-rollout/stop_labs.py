"""Stop CloudLabs labs that are running, and report each lab's status. It never starts a lab.

example: VM_PASS=... python -I stop_labs.py --lanes 4 02 03 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20

For every user: log in, open the lab page, read the status line. "Stop - Complete" is left alone. A lab that is still
starting or stopping is waited for first. A running lab ("Start - Complete") gets its Stop button clicked (a confirm
dialog or modal is accepted if one appears) and the script waits for "Stop - Complete". Headless, runs in parallel lanes.
Results and screenshots land in runs/stop-<run-id>/.
"""
import argparse, json, math, os, re, subprocess, sys, time
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.abspath(__file__))
STATUS_RE = re.compile(r"(Start|Stop)\s*-\s*[A-Za-z]+[^\n]*")


def read_status(pg):
    m = STATUS_RE.search(pg.inner_text("body"))
    return m.group(0).strip() if m else "unknown"


def stop_user(browser, n, pwd, prefix, login_url, out):
    rec = {"n": n, "before": None, "action": None, "after": None, "flags": []}
    ctx = browser.new_context(viewport={"width": 1360, "height": 800})
    try:
        pg = ctx.new_page()
        dialogs = []
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
        pg.goto(login_url, wait_until="commit", timeout=90000); pg.wait_for_selector("#sl_userName", timeout=90000)
        pg.fill("#sl_userName", f"{prefix}{n}")
        pg.fill("#sl_password", pwd)
        pg.click("#user_sign_in_button")
        pg.wait_for_url("**/dashboard", timeout=45000)
        pg.wait_for_timeout(8000)
        if pg.get_by_text("View Lab").count() != 1:
            rec["flags"].append("dashboard: expected exactly one 'View Lab'")
            return rec
        pg.get_by_text("View Lab").first.click()
        pg.wait_for_url("**/subscriptions/launch**", timeout=45000)
        pg.wait_for_timeout(8000)
        pg.wait_for_timeout(2500)
        st = read_status(pg)
        rec["before"] = st
        # wait out a start or stop that is already in progress
        t0 = time.time()
        while "InProgress" in st and time.time() - t0 < 300:
            pg.wait_for_timeout(5000)
            st = read_status(pg)
        if "InProgress" in st:
            rec["flags"].append(f"still in progress after 300 s: {st}")
            return rec
        if st.startswith("Stop - Complete"):
            rec["action"] = "already stopped"
            rec["after"] = st
            return rec
        if not st.startswith("Start - Complete"):
            rec["flags"].append(f"unexpected status: {st}")
            pg.screenshot(path=f"{out}/vm{n}_unexpected.png")
            return rec
        btn = pg.get_by_role("button", name=re.compile(r"^\s*Stop\s*$"))
        if btn.count() != 1:
            rec["flags"].append(f"Stop button count is {btn.count()}")
            pg.screenshot(path=f"{out}/vm{n}_no_stop_button.png")
            return rec
        btn.first.click()
        pg.wait_for_timeout(1800)
        pg.screenshot(path=f"{out}/vm{n}_after_stop_click.png")
        modal = pg.locator(".modal.show button, .modal.in button, [role=dialog] button")
        names = []
        for i in range(modal.count()):
            if modal.nth(i).is_visible():
                names.append(modal.nth(i).inner_text().strip())
        rec["modal_buttons"] = names
        rec["dialogs"] = dialogs
        for i in range(modal.count()):
            el = modal.nth(i)
            if el.is_visible() and re.match(r"^(Yes|OK|Confirm|Stop|Proceed|Continue)$", el.inner_text().strip(), re.I):
                el.click()
                rec["confirmed_with"] = el.inner_text().strip()
                break
        t0 = time.time()
        st = read_status(pg)
        while not st.startswith("Stop - Complete") and time.time() - t0 < 300:
            pg.wait_for_timeout(5000)
            st = read_status(pg)
        rec["after"] = st
        rec["action"] = "stopped" if st.startswith("Stop - Complete") else "clicked Stop but did not reach Stop - Complete"
        if not st.startswith("Stop - Complete"):
            rec["flags"].append(rec["action"])
        pg.screenshot(path=f"{out}/vm{n}_after.png")
        return rec
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {str(e)[:160]}")
        return rec
    finally:
        try:
            ctx.close()
        except Exception:
            pass


def worker(a):
    out = f"{BASE}/runs/stop-{a.run_id}"
    os.makedirs(out, exist_ok=True)
    pwd = os.environ["VM_PASS"]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        for n in a.users:
            rec = stop_user(b, n, pwd, a.prefix, a.login_url, out)
            with open(f"{out}/results.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            print(f"[{n}] before={rec['before']!r} -> {rec['action']} after={rec['after']!r} flags={rec['flags'] or 'none'}", flush=True)
        b.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("users", nargs="+", help="two-digit user numbers")
    ap.add_argument("--lanes", type=int, default=4)
    ap.add_argument("--prefix", default="unowinddec")
    ap.add_argument("--login-url", default="https://cloudlabs.nuvepro.com/company/UpwardandOnward/home")
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d-%H%M%S"))
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker:
        return worker(a)
    lanes = max(1, min(a.lanes, len(a.users)))
    size = math.ceil(len(a.users) / lanes)
    chunks = [a.users[i:i + size] for i in range(0, len(a.users), size)]
    procs = [subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--worker", "--run-id", a.run_id,
                               "--prefix", a.prefix, "--login-url", a.login_url, *c]) for c in chunks]
    for p in procs:
        p.wait()
    path = f"{BASE}/runs/stop-{a.run_id}/results.jsonl"
    rows = {}
    if os.path.exists(path):
        for line in open(path):
            r = json.loads(line)
            rows[r["n"]] = r
    print(f"\nSUMMARY (stop run {a.run_id})")
    for n in sorted(rows):
        r = rows[n]
        print(f"  {n}: {r['action']} ({r['before']} -> {r['after']})" + (f"  FLAGS: {'; '.join(r['flags'])}" if r["flags"] else ""))
    missing = [u for u in a.users if u not in rows]
    if missing:
        print("  no result recorded for:", " ".join(missing))


if __name__ == "__main__":
    main()
