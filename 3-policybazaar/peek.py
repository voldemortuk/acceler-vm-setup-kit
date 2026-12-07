"""Log in to one lab page headless, print its status text and buttons, save a screenshot. Touches nothing."""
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
    pg.wait_for_timeout(4000)
    os.makedirs(f"{HERE}/runs", exist_ok=True)
    pg.screenshot(path=f"{HERE}/runs/peek_{user}.png")
    print("BUTTONS:", [t.strip() for t in pg.locator("button:visible").all_inner_texts() if t.strip()])
    print(pg.inner_text("body")[:1800])
    b.close()
