"""Read-only: log the portal's own API replies on the lab page, then open Usage Trends."""
import os, sys
sys.path.insert(0, os.path.expanduser("~/acceler-vm-setup-plugin/engine"))
from playwright.sync_api import sync_playwright
from vmsetup.core import VIEW, login_to_lab
HERE = os.path.dirname(os.path.abspath(__file__))
user = sys.argv[1]
def on_resp(r):
    if r.request.resource_type in ("xhr", "fetch"):
        try:
            t = r.text()[:400].replace("\n", " ")
        except Exception:
            t = "<no body>"
        print("API", r.status, r.url.split("?")[0][-90:], "|", t, flush=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_context(viewport={"width": VIEW[0], "height": VIEW[1]}).new_page()
    pg.goto("https://cloudlabs.nuvepro.com/company/UpwardandOnward/home", wait_until="networkidle", timeout=60000)
    pg.fill("#sl_userName", user); pg.fill("#sl_password", os.environ["VM_PASS"]); pg.click("#user_sign_in_button")
    pg.wait_for_url("**/dashboard", timeout=45000); pg.wait_for_load_state("networkidle")
    pg.screenshot(path=f"{HERE}/runs/peek_dash_{user}.png")
    print("DASH:", pg.inner_text("body")[:900].replace("\n", " | "))
    pg.on("response", on_resp)
    pg.get_by_text("View Lab").first.click()
    pg.wait_for_url("**/subscriptions/launch**", timeout=45000); pg.wait_for_timeout(12000)
    pg.get_by_text("Usage Trends").first.click(); pg.wait_for_timeout(8000)
    pg.screenshot(path=f"{HERE}/runs/peek_usage_{user}.png", full_page=True)
    print("START_BUTTONS", pg.get_by_role("button", name="Start").count())
    b.close()
