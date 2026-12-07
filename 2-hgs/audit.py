"""Read-only audit of the v2 state on CloudLabs VMs: start each lab, look at the desktop and Edge the way a learner would, stop the lab.

example: VM_PASS=... python -I audit.py --run-id a1 01 02 03
It never adds, removes or renames anything. It opens Edge, checks the tabs, favorites bar, the two shortcuts (including that the
Day 2 shortcut opens a notebook named "Day 2 - RAG_Demo.ipynb"), closes Edge again, checks the desktop, and stops the lab.
Reuses the screen helpers and reference images of vmv2.py.
"""
import argparse, importlib.util, json, os, re, time
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("vmv2", f"{BASE}/vmv2.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)


def audit_vm(browser, n, pwd, run_dir):
    user = f"{V.PREFIX}{n}"
    out = f"{run_dir}/vm{n}"
    os.makedirs(out, exist_ok=True)
    rec = {"n": n, "checks": {}, "flags": [], "steps": [], "accept": {}, "obs": {}}
    ctx = browser.new_context(viewport={"width": 1360, "height": 800}, device_scale_factor=1)
    lab = gp = None
    try:
        lab = ctx.new_page()
        lab.goto(V.LOGIN, wait_until="networkidle", timeout=60000)
        lab.fill("#sl_userName", user)
        lab.fill("#sl_password", pwd)
        lab.click("#user_sign_in_button")
        lab.wait_for_url("**/dashboard", timeout=45000)
        lab.wait_for_load_state("networkidle")
        lab.get_by_text("View Lab").first.click()
        lab.wait_for_url("**/subscriptions/launch**", timeout=45000)
        lab.wait_for_load_state("networkidle")
        lab.wait_for_timeout(2500)
        rec["obs"]["lab_before"] = V.lab_status(lab)
        if "Start - Complete" not in lab.inner_text("body"):
            btn = lab.get_by_role("button", name=re.compile(r"^\s*Start\s*$"))
            btn.first.click()
            t0 = time.time()
            while "Start - Complete" not in lab.inner_text("body"):
                if time.time() - t0 > 480:
                    raise V.Abort("lab did not start")
                lab.wait_for_timeout(5000)
        for attempt in range(3):
            with ctx.expect_page(timeout=60000) as pi:
                lab.get_by_text("Web desktop").first.click()
            gp = pi.value
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
            try:
                gp.wait_for_function("() => [...document.querySelectorAll('canvas')].some(c => c.width > 100)", timeout=75000)
                break
            except Exception:
                try:
                    gp.close()
                except Exception:
                    pass
                gp = None
        if gp is None:
            raise V.Abort("web desktop never rendered")
        v = V.VM(gp, out, rec, run_dir)
        v.wait(10000)
        v.shot("a0_start")

        if not v.edge_visible():
            ds = v.desk_state()
            rec["obs"]["desktop_before"] = ds
            icon = {"final": (37, 240), "original": (37, 552)}.get(ds)
            if icon is None:
                rec["flags"].append(f"desktop layout not recognised ({ds}), Edge not opened")
            else:
                # let the taskbar finish loading, then open Edge
                t0 = time.time()
                while v.d((150, 762, 240, 798), "desk_original") > 12 and time.time() - t0 < 60:
                    v.wait(3000)
                for attempt in range(3):
                    v.dbl(*icon)
                    t0 = time.time()
                    while time.time() - t0 < 35 and not v.edge_visible():
                        if v.d((940, 18, 1050, 42), "edge_windowed") < 14:
                            v.click(993, 30)
                        v.wait(3000)
                    if v.edge_visible():
                        break
        else:
            rec["obs"]["desktop_before"] = "Edge already open"

        if v.edge_visible():
            v.wait(3000)
            v.click(1256, 105)  # Restore pages bubble X, harmless if absent
            v.clear_infobar()
            v.move(300, 700)
            v.wait(2500)
            v.shot("a1_edge")
            im = v.img()
            rec["obs"]["tabs_single"] = v.single_tab()
            rec["obs"]["favorites_empty"] = v.fav_empty()
            tiles = V.count_tiles(im)
            rec["obs"]["tiles"] = tiles
            rec["obs"]["tile1_icon"] = V.diff(V.crop(im, V.B_TILE1), V.crop(V.refimg("edge_ntp"), V.B_TILE1)) < 14
            rec["obs"]["tile2_icon"] = V.diff(V.crop(im, V.B_TILE2), V.crop(V.refimg("edge_ntp"), V.B_TILE2)) < 14
            if tiles == 3:
                v.click(680, 294)  # open the Day 2 shortcut
                ok = v.gate("tile2_opens_copy", V.B_COPY_TITLE, "colab_renamed", thr=6, timeout=55, prep=v.prep_any, soft=True)
                rec["obs"]["day2_notebook_named_correctly"] = ok
                v.shot("a2_day2")
            v.close_edge()
            rec["obs"]["edge_closed"] = not v.edge_visible()
        v.wait(1500)
        rec["obs"]["desktop_after"] = v.desk_state()
        v.shot("a3_desktop")
    except Exception as e:
        rec["flags"].append(f"{type(e).__name__}: {str(e)[:150]}")
        try:
            (gp or lab).screenshot(path=f"{out}/zz_error.png")
        except Exception:
            pass
    finally:
        if lab is not None:
            for attempt in range(4):
                try:
                    V.stop_lab(lab, rec)
                    break
                except Exception:
                    time.sleep(10)
        rec["obs"]["lab_after"] = rec.get("lab_after")
        try:
            ctx.close()
        except Exception:
            pass
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("users", nargs="+")
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d-%H%M%S"))
    a = ap.parse_args()
    run_dir = f"{BASE}/runs/audit-{a.run_id}"
    os.makedirs(run_dir, exist_ok=True)
    pwd = os.environ["VM_PASS"]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        for n in a.users:
            rec = audit_vm(b, n, pwd, run_dir)
            with open(f"{run_dir}/results.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            print(f"[{n}] AUDITED {json.dumps(rec['obs'])} flags={rec['flags'] or 'none'}", flush=True)
        b.close()
    print("ALL_DONE", flush=True)


if __name__ == "__main__":
    main()
