"""Teach loop, part 1: open ONE VM's web desktop in a visible Chrome window and keep it open so it can be driven step by step.

Starts the lab if it is stopped, opens the web desktop, prints READY, then keeps the window open until the file
<job>/runs/session/close exists (or 45 minutes pass). A debug port (9222) is open meanwhile so `vmsetup act` can attach.
The lab is NOT stopped when the session ends: stop it afterwards with `vmsetup stop`.
Warning: a second web desktop connection to the same Windows user can take over a session that is open in another browser.
"""
import os, re, time

from playwright.sync_api import sync_playwright

from .core import VIEW, login_to_lab, lab_status, register_secret


def run(job_dir, recipe, n, pwd):
    register_secret(pwd)
    out = os.path.join(job_dir, "runs", "session")
    os.makedirs(out, exist_ok=True)
    close_flag = os.path.join(out, "close")
    if os.path.exists(close_flag):
        os.remove(close_flag)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False, slow_mo=60,
                              args=["--remote-debugging-port=9222", "--window-size=1400,900", "--window-position=40,40"])
        ctx = b.new_context(viewport={"width": VIEW[0], "height": VIEW[1]}, device_scale_factor=1)  # 1x like the engine: a 2x screenshot makes a poor reference
        pg = ctx.new_page()
        login_to_lab(pg, f"{recipe['portal']['user_prefix']}{n}", pwd, recipe["portal"])
        print("LAB_STATUS_AT_LOGIN:", lab_status(pg), flush=True)
        if "Start - Complete" not in pg.inner_text("body"):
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
        gp.screenshot(path=f"{out}/ready.png")
        print("PAGE_SIZE", gp.evaluate("[innerWidth, innerHeight]"), flush=True)
        print("READY", flush=True)
        t0 = time.time()
        while time.time() - t0 < 2700 and not os.path.exists(close_flag):
            time.sleep(2)
        b.close()
