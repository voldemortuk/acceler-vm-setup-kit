"""Stop CloudLabs labs that are running and report each lab's status. It never starts a lab.

For every user: log in, open the lab page, read the status line. "Stop - Complete" is left alone. A lab that is still starting or
stopping is waited for first. A running lab ("Start - Complete") gets its Stop button clicked (a confirm dialog or modal is accepted
if one appears) and the status is polled until "Stop - Complete". The portal's status text can lag for a minute after a stop,
so a lab that shows running right after a sweep deserves one more look.
"""
import json, re, time

from . import core
from .core import log, lab_status, login_to_lab, register_secret, VIEW


def stop_user(browser, n, pwd, recipe, out):
    rec = {"n": n, "before": None, "action": None, "after": None, "flags": []}
    register_secret(pwd)
    ctx = browser.new_context(viewport={"width": VIEW[0], "height": VIEW[1]})
    try:
        pg = ctx.new_page()
        dialogs = []
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
        login_to_lab(pg, f"{recipe['portal']['user_prefix']}{n}", pwd, recipe["portal"])
        st = lab_status(pg)
        rec["before"] = st
        t0 = time.time()
        while "InProgress" in st and time.time() - t0 < 300:
            pg.wait_for_timeout(5000)
            st = lab_status(pg)
        if "InProgress" in st:
            rec["flags"].append(f"still in progress after 300 s: {st}")
            return rec
        if st.startswith("Stop"):
            rec["action"], rec["after"] = "already stopped", st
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
        modal = pg.locator(".modal.show button, .modal.in button, [role=dialog] button")
        for i in range(modal.count()):
            el = modal.nth(i)
            if el.is_visible() and re.match(r"^(Yes|OK|Confirm|Stop|Proceed|Continue)$", el.inner_text().strip(), re.I):
                el.click()
                break
        t0 = time.time()
        st = lab_status(pg)
        while not st.startswith("Stop - Complete") and time.time() - t0 < 300:
            pg.wait_for_timeout(5000)
            st = lab_status(pg)
        rec["after"] = st
        rec["action"] = "stopped" if st.startswith("Stop - Complete") else "clicked Stop but did not reach Stop - Complete"
        if not st.startswith("Stop - Complete"):
            rec["flags"].append(rec["action"])
        return rec
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {core.redact(str(e))[:160]}")
        return rec
    finally:
        try:
            ctx.close()
        except Exception:
            pass


def worker(browser, users, pwd, recipe, out):
    for n in users:
        rec = stop_user(browser, n, pwd, recipe, out)
        with open(f"{out}/results.jsonl", "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        log(f"[{n}] STOP {rec['action']} ({rec['before']!r} -> {rec['after']!r}) flags={rec['flags'] or 'none'}")


def summary(out, users):
    rows = {}
    try:
        with open(f"{out}/results.jsonl") as fh:
            for line in fh:
                r = json.loads(line)
                rows[r["n"]] = r
    except FileNotFoundError:
        pass
    still = []
    for n in sorted(rows):
        r = rows[n]
        if r["flags"] or not str(r["after"]).startswith("Stop"):
            still.append(n)
    missing = [u for u in users if u not in rows]
    return rows, still, missing
