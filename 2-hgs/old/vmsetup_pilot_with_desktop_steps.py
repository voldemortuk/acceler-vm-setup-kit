"""Set up Nuvepro CloudLabs Windows VMs (same steps as the user03 test).

usage: VM_PASS=... python vmsetup.py [--pilot] [--pos X,Y] 05 06 ...
"""
import argparse, io, json, os, re, sys, time
from playwright.sync_api import sync_playwright
from PIL import Image, ImageChops, ImageStat

BASE = "/private/tmp/claude-501/-Users-macbook/e20bad9c-33ca-4175-aa0b-1e87f61973ad/scratchpad"
SH = f"{BASE}/shots"
LOGIN = "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"
NAME = "HGS FDE Accelerator Content Folder"
LINK = "https://drive.google.com/drive/u/0/folders/1wA0uT_1Kd11G5CWOrvw0ZHqE5M6yamXi"

# regions in "displayed" coords (2520 px wide view of the screenshot), used for pixel checks
TILES = (950, 500, 1600, 620)
TOPBAR = (0, 0, 1000, 200)
ICONS = (0, 0, 300, 1150)


def log(*a):
    print(*a, flush=True)


def crop_img(im, box):
    s = im.width / 2520.0
    c = im.crop(tuple(int(v * s) for v in box)).convert("RGB")
    return c.resize((box[2] - box[0], box[3] - box[1]))


def ref(path, box):
    return crop_img(Image.open(path), box)


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]


def grab(gp, box):
    return crop_img(Image.open(io.BytesIO(gp.screenshot())), box)


def shot(gp, out, name):
    p = f"{out}/{name}.png"
    gp.screenshot(path=p)
    return p


def chk(rec, tag, gp, box, refimg, thr):
    d = diff(grab(gp, box), refimg)
    ok = d < thr
    rec["checks"][tag] = round(d, 1)
    if not ok:
        rec["flags"].append(f"{tag} mismatch ({d:.1f} >= {thr})")
    log(f"  [{rec['n']}] check {tag}: {d:.1f} {'ok' if ok else 'MISMATCH'}")
    return ok


def drag(gp, x0, y0, x1, y1, n=20):
    gp.mouse.move(x0, y0)
    gp.wait_for_timeout(300)
    gp.mouse.down()
    gp.wait_for_timeout(200)
    for i in range(1, n + 1):
        gp.mouse.move(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)
        gp.wait_for_timeout(25)
    gp.wait_for_timeout(300)
    gp.mouse.up()
    gp.wait_for_timeout(900)


def wait_flag(name, timeout=1800):
    p = f"{BASE}/{name}"
    t0 = time.time()
    while time.time() - t0 < timeout:
        if os.path.exists(p):
            return True
        time.sleep(2)
    return False


# references measured on user03
R_TILES_BEFORE = ref(f"{SH}/08_desktop.png", TILES)
R_TOPBAR = ref(f"{SH}/08_desktop.png", TOPBAR)
R_TILES_ADD = ref(f"{SH}/12_after_add.png", TILES)
R_TILES_REMOVED = ref(f"{SH}/19_after_remove.png", TILES)
R_ICONS_AFTER_DELETE = ref(f"{SH}/21_after_delete.png", ICONS)


def run_user(browser, n, pwd, pilot):
    user = f"unowindowsnovuser{n}"
    out = f"{SH}/vm{n}"
    os.makedirs(out, exist_ok=True)
    rec = {"n": n, "user": user, "checks": {}, "flags": [], "steps": []}
    ctx = browser.new_context(viewport={"width": 1360, "height": 800})
    gp = None
    try:
        pg = ctx.new_page()
        log(f"[{n}] login")
        pg.goto(LOGIN, wait_until="networkidle", timeout=60000)
        pg.fill("#sl_userName", user)
        pg.fill("#sl_password", pwd)
        pg.click("#user_sign_in_button")
        pg.wait_for_url("**/dashboard", timeout=45000)
        pg.wait_for_load_state("networkidle")
        if pg.get_by_text("View Lab").count() != 1:
            rec["flags"].append("dashboard: expected exactly one 'View Lab'")
            shot(pg, out, "a0_dashboard")
            return rec
        pg.get_by_text("View Lab").first.click()
        pg.wait_for_url("**/subscriptions/launch**", timeout=45000)
        pg.wait_for_load_state("networkidle")
        pg.wait_for_timeout(2500)

        body = pg.inner_text("body")
        if "Start - Complete" in body:
            log(f"[{n}] lab already started")
            rec["steps"].append("lab already started")
        else:
            btn = pg.get_by_role("button", name=re.compile(r"^\s*Start\s*$"))
            if btn.count() != 1:
                rec["flags"].append("start button not found exactly once")
                shot(pg, out, "a1_no_start_button")
                return rec
            log(f"[{n}] clicking Start")
            btn.first.click()
            t0 = time.time()
            started = False
            while time.time() - t0 < 480:
                pg.wait_for_timeout(5000)
                body = pg.inner_text("body")
                if "Start - Complete" in body:
                    started = True
                    break
                if re.search(r"(Start|Stop)\s*-\s*(Failed|Error)", body):
                    break
            rec["steps"].append(f"lab start took {int(time.time() - t0)}s")
            if not started:
                rec["flags"].append("lab did not reach 'Start - Complete'")
                shot(pg, out, "a2_start_failed")
                return rec
            log(f"[{n}] lab started in {int(time.time() - t0)}s")
        shot(pg, out, "a3_lab_started")

        with ctx.expect_page(timeout=60000) as pi:
            pg.get_by_text("Web desktop").first.click()
        gp = pi.value
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
        gp.bring_to_front()
        gp.wait_for_selector("canvas", timeout=90000)
        log(f"[{n}] web desktop open, waiting for Edge")

        t0 = time.time()
        edge_ok = False
        while time.time() - t0 < 150:
            gp.wait_for_timeout(4000)
            if diff(grab(gp, TOPBAR), R_TOPBAR) < 18:
                edge_ok = True
                break
        shot(gp, out, "b0_edge_wait")
        if not edge_ok:
            rec["flags"].append("Edge not seen on the desktop after 150s, Edge steps skipped")
        else:
            gp.wait_for_timeout(2000)
            gp.mouse.click(1161, 269)  # "Got it" on the first-run popup (harmless if absent)
            gp.wait_for_timeout(1000)
            shot(gp, out, "b1_edge_initial")
            if chk(rec, "tiles_before", gp, TILES, R_TILES_BEFORE, 14):
                gp.mouse.click(765, 294)  # Add shortcut tile
                gp.wait_for_timeout(1800)
                gp.mouse.click(679, 428)  # Name field
                gp.wait_for_timeout(400)
                gp.keyboard.type(NAME, delay=50)
                gp.mouse.click(679, 504)  # URL field
                gp.wait_for_timeout(400)
                gp.keyboard.type(LINK, delay=50)
                gp.wait_for_timeout(800)
                shot(gp, out, "b2_dialog_filled")
                gp.mouse.click(606, 560)  # Add
                gp.wait_for_timeout(2200)
                gp.mouse.move(300, 700)
                gp.wait_for_timeout(800)
                shot(gp, out, "b3_after_add")
                if chk(rec, "tiles_after_add", gp, TILES, R_TILES_ADD, 16):
                    gp.mouse.move(552, 300)  # hover Day 1 Slides
                    gp.wait_for_timeout(1200)
                    gp.mouse.click(583, 280)  # the ... button
                    gp.wait_for_timeout(1300)
                    shot(gp, out, "b4_tile_menu")
                    gp.mouse.click(633, 345)  # Remove
                    gp.wait_for_timeout(1500)
                    gp.mouse.move(300, 700)
                    gp.wait_for_timeout(900)
                    shot(gp, out, "b5_after_remove")
                    chk(rec, "tiles_removed", gp, TILES, R_TILES_REMOVED, 16)
                    rec["steps"].append("HGS shortcut added, Day 1 Slides tile removal attempted")
            # close Edge so the profile is flushed and the desktop shows
            gp.mouse.click(1337, 20)
            gp.wait_for_timeout(2500)

        shot(gp, out, "d0_before_delete")
        drag(gp, 178, 416, 2, 105)  # rubber-band over the four shortcuts
        gp.wait_for_timeout(700)
        d1 = shot(gp, out, "d1_selected")

        proceed = True
        if pilot:
            log("AWAIT_REVIEW selection screenshot saved; waiting for pilot_go_delete")
            if not wait_flag("pilot_go_delete"):
                rec["flags"].append("pilot review timed out")
                proceed = False
            else:
                crop_img(Image.open(d1), ICONS).save(f"{BASE}/ref_selected.png")
        else:
            rs = f"{BASE}/ref_selected.png"
            if not os.path.exists(rs):
                rec["flags"].append("no ref_selected.png")
                proceed = False
            else:
                proceed = chk(rec, "icons_selected", gp, ICONS, Image.open(rs), 6)
        if proceed:
            gp.keyboard.press("Delete")
            gp.wait_for_timeout(2800)
            shot(gp, out, "d2_after_delete")
            if chk(rec, "icons_after_delete", gp, ICONS, R_ICONS_AFTER_DELETE, 8):
                drag(gp, 37, 448, 37, 135)  # VS Code up
                drag(gp, 37, 551, 37, 238)  # Edge up
                gp.mouse.click(400, 700)
                gp.wait_for_timeout(1200)
                dfin = shot(gp, out, "d3_final")
                if pilot:
                    crop_img(Image.open(dfin), ICONS).save(f"{BASE}/ref_final.png")
                    rec["steps"].append("desktop cleaned (pilot, review final)")
                else:
                    rf = f"{BASE}/ref_final.png"
                    if os.path.exists(rf):
                        chk(rec, "icons_final", gp, ICONS, Image.open(rf), 8)
                    rec["steps"].append("desktop cleaned")
        if pilot:
            log("AWAIT_CLOSE pilot finished; window stays open until pilot_close")
            wait_flag("pilot_close")
        return rec
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {str(e)[:160]}")
        try:
            shot(gp or ctx.pages[0], out, "z_error")
        except Exception:
            pass
        return rec
    finally:
        try:
            ctx.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("users", nargs="+")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--pos", default="40,40")
    a = ap.parse_args()
    pwd = os.environ["VM_PASS"]
    for f in ("pilot_go_delete", "pilot_close"):
        if a.pilot and os.path.exists(f"{BASE}/{f}"):
            os.remove(f"{BASE}/{f}")
    args = ["--window-size=1400,900", f"--window-position={a.pos}"]
    if a.pilot:
        args.append("--remote-debugging-port=9222")
    results = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False, slow_mo=150, args=args)
        for n in a.users:
            t0 = time.time()
            rec = run_user(b, n, pwd, a.pilot)
            rec["seconds"] = int(time.time() - t0)
            results.append(rec)
            with open(f"{BASE}/results.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            log(f"[{n}] DONE in {rec['seconds']}s flags={rec['flags'] or 'none'}")
        b.close()
    log("ALL_DONE")
    for r in results:
        log(f"  {r['n']}: {'OK' if not r['flags'] else 'FLAGGED: ' + '; '.join(r['flags'])} ({r['seconds']}s)")


if __name__ == "__main__":
    main()
