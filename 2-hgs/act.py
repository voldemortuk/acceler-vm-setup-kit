"""Run a list of actions on the open session page (see session.py; debug port 9222), then save last.png.

usage: python -I act.py '[["click",19,60],["wait",2000],["shot","after_back"]]'

actions (page coordinates, viewport 1360x800):
  ["click",x,y] ["rclick",x,y] ["dblclick",x,y] ["move",x,y]
  ["type","text"]        type into the focused field with key events (exact characters, 50 ms apart)
  ["press","Escape"]     one key, never a chord
  ["drag",x0,y0,x1,y1]   press at the start, move in small steps, release
  ["wait",ms]  ["shot","name"]   screenshot to runs/session/<name>.png
  ["clip"]               print the clipboard of the Mac side (the VM clipboard is synced into it)
  ["setclip","text"]     put text on the Mac clipboard
It stops with an error if the page is not 1360x800.
"""
import json, os, sys
from playwright.sync_api import sync_playwright

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "session")
os.makedirs(OUT, exist_ok=True)


def main():
    acts = json.loads(sys.argv[1])
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://localhost:9222")
        gp = [q for c in b.contexts for q in c.pages if "wae.nuvepro.com" in q.url][0]
        gp.bring_to_front()
        size = gp.evaluate("[innerWidth, innerHeight]")
        if size != [1360, 800]:
            # the window was resized by hand; put the emulated viewport back and re-check before any click
            gp.set_viewport_size({"width": 1360, "height": 800})
            gp.wait_for_timeout(3500)
            size = gp.evaluate("[innerWidth, innerHeight]")
            if size != [1360, 800]:
                sys.exit(f"page size is {size}, expected [1360, 800]; do not resize the window")
        for a in acts:
            k = a[0]
            if k in ("click", "rclick", "dblclick"):
                # the remote desktop needs the pointer to arrive before the press, so move, pause, press, pause, release
                # native Edge menus only highlight an item after real pointer movement over it, so approach, pause, then press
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
                # ["drag",x0,y0,x1,y1]: approach, press, many small moves, release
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
                gp.screenshot(path=f"{OUT}/{a[1]}.png")
            elif k == "clip":
                print("CLIP:", gp.evaluate("navigator.clipboard.readText()"))
            elif k == "setclip":
                gp.evaluate("t => navigator.clipboard.writeText(t)", a[1])
            else:
                sys.exit(f"unknown action {a}")
        gp.screenshot(path=f"{OUT}/last.png")


if __name__ == "__main__":
    main()
