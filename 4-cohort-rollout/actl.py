"""Teach loop, part 2: run a list of actions on the open session page (see `vmsetup session`; debug port 9222), then save last.png.

usage: python actl.py unowinddec03 9303 '[["click",19,60],["shot","x"]]'   (lane version of act2: user and port given)

actions (page coordinates, viewport 1360x800):
  ["click",x,y] ["rclick",x,y] ["dblclick",x,y] ["move",x,y]
  ["type","text"]        type into the focused field with key events (exact characters, 50 ms apart)
  ["press","Escape"]     one key, never a chord (Control+A can leave Control stuck inside the VM)
  ["drag",x0,y0,x1,y1]   press at the start, move in small steps, release
  ["wait",ms]  ["shot","name"]   screenshot to <job>/runs/session/<name>.png
  ["clip"]               print the clipboard of the Mac side (the VM clipboard is synced into it)
  ["setclip","text"]     put text on the Mac clipboard
It stops with an error if the page is not 1360x800.
"""
import json, os, sys

from playwright.sync_api import sync_playwright

VIEW = (1360, 800)


def run(job_dir, user, port, acts_json):
    out = os.path.join(job_dir, "runs", user)
    os.makedirs(out, exist_ok=True)
    acts = json.loads(acts_json)
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(f"http://localhost:{port}")
        gp = [q for c in b.contexts for q in c.pages if "/guacamole/" in q.url][0]
        gp.bring_to_front()
        size = gp.evaluate("[innerWidth, innerHeight]")
        if size != list(VIEW):
            # the window was resized by hand; put the emulated viewport back and re-check before any click
            gp.set_viewport_size({"width": VIEW[0], "height": VIEW[1]})
            gp.wait_for_timeout(3500)
            size = gp.evaluate("[innerWidth, innerHeight]")
            if size != list(VIEW):
                sys.exit(f"page size is {size}, expected {list(VIEW)}; do not resize the window")
        for a in acts:
            k = a[0]
            if k in ("click", "rclick", "dblclick"):
                # the remote desktop needs the pointer to arrive before the press: approach, pause, press, pause, release
                gp.mouse.move(a[1] - 8, a[2] - 6)
                gp.wait_for_timeout(250)
                gp.mouse.move(a[1], a[2])
                gp.wait_for_timeout(500)
                btn = "right" if k == "rclick" else "left"
                for _ in range(2 if k == "dblclick" else 1):
                    gp.mouse.down(button=btn)
                    gp.wait_for_timeout(90)
                    gp.mouse.up(button=btn)
                    gp.wait_for_timeout(120)
            elif k == "drag":
                gp.mouse.move(a[1] - 6, a[2] - 4)
                gp.wait_for_timeout(250)
                gp.mouse.move(a[1], a[2])
                gp.wait_for_timeout(500)
                gp.mouse.down()
                gp.wait_for_timeout(250)
                for i in range(1, 25):
                    gp.mouse.move(a[1] + (a[3] - a[1]) * i / 24, a[2] + (a[4] - a[2]) * i / 24)
                    gp.wait_for_timeout(40)
                gp.wait_for_timeout(400)
                gp.mouse.up()
                gp.wait_for_timeout(900)
            elif k == "move":
                gp.mouse.move(a[1], a[2])
            elif k == "type":
                gp.keyboard.type(a[1], delay=50)
            elif k == "press":
                gp.keyboard.press(a[1])
            elif k == "wait":
                gp.wait_for_timeout(a[1])
            elif k == "shot":
                gp.screenshot(path=f"{out}/{a[1]}.png", scale="css")  # 1x like the engine, whatever the screen's pixel density
            elif k == "clip":
                print("CLIP:", gp.evaluate("navigator.clipboard.readText()"))
            elif k == "setclip":
                gp.evaluate("t => navigator.clipboard.writeText(t)", a[1])
            else:
                sys.exit(f"unknown action {a}")
        gp.screenshot(path=f"{out}/last.png", scale="css")

if __name__ == "__main__":
    run(os.path.dirname(os.path.abspath(__file__)), sys.argv[1], sys.argv[2], sys.argv[3])
