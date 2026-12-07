"""Type the value of the SECRET environment variable into the focused field of the open VM session.
Nothing is printed or written: the value only ever lives in the environment of this one process."""
import os
from playwright.sync_api import sync_playwright
s = os.environ["SECRET"]
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://localhost:" + os.environ.get("PORT", "9222"))
    gp = [q for c in b.contexts for q in c.pages if "/guacamole/" in q.url][0]
    gp.bring_to_front()
    prev = ""
    for ch in s:
        if ch == prev:
            gp.wait_for_timeout(120)
        gp.keyboard.type(ch)
        gp.wait_for_timeout(70)
        prev = ch
    print("typed", len(s), "chars")
