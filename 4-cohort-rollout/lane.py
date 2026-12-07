"""Job-local copy of `vmsetup session` with a login that waits for the form, not for network idle
(the portal home page kept a request open and the engine's goto timed out). Debug port 9222 for `vmsetup act`.
usage: VM_PASS=... python lane.py unowinddec03 9303   (one VM per debug port, headless, output in runs/<user>)
PORTAL_URL overrides the portal home page. The session ends after 9000 s or when runs/<user>/close exists.
"""
import os, re, sys, time
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "runs", sys.argv[1]); os.makedirs(OUT, exist_ok=True)
PORT = sys.argv[2]
CLOSE = os.path.join(OUT, "close")
if os.path.exists(CLOSE): os.remove(CLOSE)
user, pwd = sys.argv[1], os.environ["VM_PASS"]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, slow_mo=60,
                          args=[f"--remote-debugging-port={PORT}", "--window-size=1400,900", "--window-position=40,40"])
    ctx = b.new_context(viewport={"width": 1360, "height": 800}, device_scale_factor=1)
    pg = ctx.new_page()
    for attempt in range(4):
        try:
            pg.goto(os.environ.get("PORTAL_URL", "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"), wait_until="commit", timeout=90000)
            pg.wait_for_selector("#sl_userName", timeout=90000)
            break
        except Exception as e:
            print("LOGIN_PAGE_RETRY", attempt, type(e).__name__, flush=True)
    pg.fill("#sl_userName", user); pg.fill("#sl_password", pwd); pg.click("#user_sign_in_button")
    pg.wait_for_url("**/dashboard", timeout=90000)
    pg.get_by_text("View Lab").first.wait_for(timeout=90000)
    pg.get_by_text("View Lab").first.click()
    pg.wait_for_url("**/subscriptions/launch**", timeout=90000)
    pg.wait_for_timeout(15000)
    body = pg.inner_text("body")
    print("LAB_PAGE:", " | ".join(x.strip() for x in body.split("\n") if x.strip())[-420:], flush=True)
    if "Start - Complete" not in body:
        btn = pg.get_by_role("button", name=re.compile(r"^\s*Start\s*$"))
        if btn.count() == 0:
            pg.screenshot(path=f"{OUT}/no_start.png"); print("ERROR no Start button", flush=True); b.close(); sys.exit(1)
        btn.first.click(); t0 = time.time()
        while time.time() - t0 < 480 and "Start - Complete" not in pg.inner_text("body"):
            pg.wait_for_timeout(5000)
        print(f"LAB_STARTED_IN {int(time.time() - t0)}s", flush=True)
        pg.wait_for_timeout(60000)
    with ctx.expect_page(timeout=90000) as pi:
        pg.get_by_text("Web desktop").first.click()
    gp = pi.value
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
    gp.bring_to_front(); gp.wait_for_selector("canvas", timeout=120000); gp.wait_for_timeout(10000)
    try:
        gp.screenshot(path=f"{OUT}/ready.png", scale="css", timeout=20000)
    except Exception as e:
        print("READY_SHOT_FAILED", type(e).__name__, flush=True)  # a slow first paint must not end the session
    print("PAGE_SIZE", gp.evaluate("[innerWidth, innerHeight]"), flush=True)
    print("READY", flush=True)
    t0 = time.time()
    while time.time() - t0 < 9000 and not os.path.exists(CLOSE):
        time.sleep(2)
    b.close()
