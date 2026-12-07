"""Open ONE VM's web desktop in a visible Chrome window and keep it open so it can be driven or inspected step by step.

example: VM_PASS=... python -I session.py 02
Starts the lab if it is stopped, opens the web desktop, prints READY, then keeps the window open until the file
runs/session/close exists (or 45 minutes pass). A debug port (9222) is open meanwhile so a second script can attach with
playwright's connect_over_cdp and use the page "wae.nuvepro.com". Page size is fixed at 1360x800.
Warning: a second web desktop connection to the same Windows user can take over a session that is open in another browser.
"""
import argparse, os, re, time
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f"{BASE}/runs/session"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("user", help="two-digit user number, e.g. 02")
    ap.add_argument("--prefix", default="unowindowsnovuser")
    ap.add_argument("--login-url", default="https://cloudlabs.nuvepro.com/company/UpwardandOnward/home")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    close_flag = f"{OUT}/close"
    if os.path.exists(close_flag):
        os.remove(close_flag)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False, slow_mo=60,
                              args=["--remote-debugging-port=9222", "--window-size=1400,900", "--window-position=40,40"])
        ctx = b.new_context(viewport={"width": 1360, "height": 800})
        pg = ctx.new_page()
        pg.goto(a.login_url, wait_until="networkidle", timeout=60000)
        pg.fill("#sl_userName", f"{a.prefix}{a.user}")
        pg.fill("#sl_password", os.environ["VM_PASS"])
        pg.click("#user_sign_in_button")
        pg.wait_for_url("**/dashboard", timeout=45000)
        pg.wait_for_load_state("networkidle")
        pg.get_by_text("View Lab").first.click()
        pg.wait_for_url("**/subscriptions/launch**", timeout=45000)
        pg.wait_for_load_state("networkidle")
        pg.wait_for_timeout(2500)
        body = pg.inner_text("body")
        print("LAB_STATUS_AT_LOGIN:", re.search(r"(Start|Stop)\s*-\s*\w+[^\n]*", body).group(0) if re.search(r"(Start|Stop)\s*-\s*\w+", body) else "unknown", flush=True)
        if "Start - Complete" not in body:
            pg.get_by_role("button", name=re.compile(r"^\s*Start\s*$")).first.click()
            t0 = time.time()
            while time.time() - t0 < 480:
                pg.wait_for_timeout(5000)
                if "Start - Complete" in pg.inner_text("body"):
                    break
            print(f"LAB_STARTED_IN {int(time.time() - t0)}s", flush=True)
        with ctx.expect_page(timeout=60000) as pi:
            pg.get_by_text("Web desktop").first.click()
        gp = pi.value
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
        gp.bring_to_front()
        gp.wait_for_selector("canvas", timeout=90000)
        gp.wait_for_timeout(8000)
        gp.screenshot(path=f"{OUT}/ready.png")
        print("PAGE_SIZE", gp.evaluate("[innerWidth, innerHeight]"), flush=True)
        print("READY", flush=True)
        t0 = time.time()
        while time.time() - t0 < 2700 and not os.path.exists(close_flag):
            time.sleep(2)
        b.close()


if __name__ == "__main__":
    main()
