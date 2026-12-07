"""Read-only: reload the lab page a few times and open the Events tab to see why there is no Start button."""
import os, sys
sys.path.insert(0, os.path.expanduser("~/acceler-vm-setup-plugin/engine"))
from playwright.sync_api import sync_playwright
from vmsetup.core import VIEW, login_to_lab
HERE = os.path.dirname(os.path.abspath(__file__))
user = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_context(viewport={"width": VIEW[0], "height": VIEW[1]}).new_page()
    login_to_lab(pg, user, os.environ["VM_PASS"], {"login_url": "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"})
    for i in range(4):
        pg.wait_for_timeout(15000)
        body = pg.inner_text("body")
        has = pg.get_by_role("button", name="Start").count()
        print(i, "start_buttons", has, "| notice" if "Lab not started" in body else "| no notice", flush=True)
        if has:
            break
        pg.reload(wait_until="networkidle"); 
    pg.get_by_text("Events").first.click(); pg.wait_for_timeout(6000)
    pg.screenshot(path=f"{HERE}/runs/peek_events_{user}.png", full_page=True)
    print(pg.inner_text("body")[-1500:])
    b.close()
