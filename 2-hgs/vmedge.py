"""Nuvepro CloudLabs Windows VM setup: start the lab, open the web desktop, then in Edge add a New tab
shortcut and remove the first tile (Day 1 slides). Desktop cleanup is NOT part of this script.

Password comes from the VM_PASS environment variable (never stored in files).
For several VMs at once use run_lanes.py. See README.md for the full picture.

example: VM_PASS=... python -I vmedge.py --verify 05
         VM_PASS=... python -I vmedge.py --name "My folder" --link https://example.com 06 07
"""
import argparse, io, json, os, re, time
from playwright.sync_api import sync_playwright
from PIL import Image, ImageChops, ImageStat

BASE = os.path.dirname(os.path.abspath(__file__))
REFS = f"{BASE}/refs"          # reference screenshots of the expected Edge states (from user03)
SH = f"{BASE}/runs/manual"     # per-VM screenshots go here; main() points it at runs/<run-id>
LOGIN = "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"
PREFIX = "unowindowsnovuser"   # login id = PREFIX + two-digit number
NAME = "HGS FDE Accelerator Content Folder"
LINK = "https://drive.google.com/drive/u/0/folders/1wA0uT_1Kd11G5CWOrvw0ZHqE5M6yamXi"

# boxes in "displayed" coords (2520 px wide view of a 2720x1600 screenshot of the 1360x800 page)
CONTROLS = (2270, 10, 2500, 70)          # Edge min/max/close buttons
INFO_BTN = (1570, 230, 1720, 275)        # blue "Set as default" button of the PDF infobar
INFO_BAND = (1100, 235, 1500, 270)       # white band of the infobar
# centre of each tile icon only (the rounded corners show the wallpaper, which differs per VM)
SLOTS3 = [(1079, 521, 1124, 566), (1237, 521, 1282, 566), (1394, 521, 1439, 566)]
SLOTS4 = [(1001, 521, 1046, 566), (1159, 521, 1204, 566), (1316, 521, 1361, 566), (1474, 521, 1519, 566)]


def log(*a):
    print(*a, flush=True)


def crop_img(im, box):
    s = im.width / 2520.0
    c = im.crop(tuple(int(v * s) for v in box)).convert("RGB")
    return c.resize((box[2] - box[0], box[3] - box[1]))


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]


def grab(gp, box):
    return crop_img(Image.open(io.BytesIO(gp.screenshot())), box)


def shot(gp, out, name):
    p = f"{out}/{name}.png"
    gp.screenshot(path=p)
    return p


def refs(path, boxes):
    im = Image.open(path)
    return [crop_img(im, b) for b in boxes]


# references measured on user03 (icon art on white tiles, independent of wallpaper)
R_CONTROLS = refs(f"{REFS}/08_desktop.png", [CONTROLS])[0]
R_3_BEFORE = refs(f"{REFS}/08_desktop.png", SLOTS3)       # Slides, Demo, Add
R_4_AFTER_ADD = refs(f"{REFS}/12_after_add.png", SLOTS4)  # Slides, Demo, HGS, Add
R_3_AFTER_REMOVE = refs(f"{REFS}/19_after_remove.png", SLOTS3)  # Demo, HGS, Add


def icons_match(rec, tag, gp, boxes, ref_list, thr=14):
    cur = Image.open(io.BytesIO(gp.screenshot()))
    ds = [round(diff(crop_img(cur, b), r), 1) for b, r in zip(boxes, ref_list)]
    ok = all(d < thr for d in ds)
    rec["checks"][tag] = ds
    log(f"  [{rec['n']}] {tag}: {ds} {'ok' if ok else 'MISMATCH'}")
    return ok


def infobar_present(gp):
    cur = Image.open(io.BytesIO(gp.screenshot()))
    r, g, b = ImageStat.Stat(crop_img(cur, INFO_BTN)).mean[:3]
    w = ImageStat.Stat(crop_img(cur, INFO_BAND).convert("L")).mean[0]
    return (b > 140 and r < 90 and w > 225)


def edge_visible(gp):
    return diff(grab(gp, CONTROLS), R_CONTROLS) < 15


def frame_ok(gp):
    return gp.evaluate("[window.innerWidth, window.innerHeight]") == [1360, 800]


def sub(boxes, idx):
    return [boxes[i] for i in idx]


def white_tile(gp, box):
    """The HGS tile icon sits on a white rounded square, so its centre is bright."""
    cur = Image.open(io.BytesIO(gp.screenshot()))
    return ImageStat.Stat(crop_img(cur, box).convert("L")).mean[0] > 185


def page_state(rec, gp, out):
    """Return 'A' [Slides, Demo, Add], 'B' [Slides, Demo, HGS, Add], 'C' [Demo, HGS, Add] or None."""
    for attempt in (1, 2):
        # the infobar can show up a moment after the page loads, so watch for it briefly
        quiet = 0
        for _ in range(7):
            if infobar_present(gp):
                gp.mouse.click(1336, 136)
                gp.wait_for_timeout(1500)
                rec["steps"].append("closed Edge PDF-viewer infobar")
                quiet = 0
            else:
                quiet += 1
                if quiet >= 3:
                    break
                gp.wait_for_timeout(1000)
        gp.mouse.click(1161, 269)  # first-run "Got it" popup, harmless if absent
        gp.wait_for_timeout(900)
        gp.mouse.move(300, 700)
        gp.wait_for_timeout(500)
        shot(gp, out, f"b1_edge_try{attempt}")
        cur = Image.open(io.BytesIO(gp.screenshot()))

        def d(boxes, refl, idx):
            return [round(diff(crop_img(cur, boxes[i]), refl[i]), 1) for i in idx]

        a = d(SLOTS3, R_3_BEFORE, [0, 1, 2])
        b = d(SLOTS4, R_4_AFTER_ADD, [0, 1, 3])
        c = d(SLOTS3, R_3_AFTER_REMOVE, [0, 2])
        rec["checks"][f"state_try{attempt}"] = {"A": a, "B": b, "C": c}
        log(f"  [{rec['n']}] state check try{attempt}: A={a} B={b} C={c}")
        if all(x < 14 for x in a):
            return "A"
        if all(x < 14 for x in b) and white_tile(gp, SLOTS4[2]):
            return "B"
        if all(x < 14 for x in c) and white_tile(gp, SLOTS3[1]):
            return "C"
        if attempt == 1:
            # first tab may be an Edge 'what's new' page: send this tab to the New tab page
            gp.mouse.click(540, 60)
            gp.wait_for_timeout(500)
            gp.keyboard.type("edge://newtab", delay=60)
            gp.keyboard.press("Enter")
            gp.wait_for_timeout(3500)
            rec["steps"].append("navigated tab to edge://newtab")
    return None


def add_shortcut(rec, gp, out):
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
    ok = icons_match(rec, "tiles_after_add", gp, sub(SLOTS4, [0, 1, 3]), sub(R_4_AFTER_ADD, [0, 1, 3])) \
        and white_tile(gp, SLOTS4[2])
    if ok:
        rec["steps"].append("HGS shortcut added")
    else:
        rec["flags"].append("after Add the tiles are not [Slides, Demo, HGS, Add]")
    return ok


def remove_first_tile(rec, gp, out):
    gp.mouse.move(552, 300)  # hover first tile
    gp.wait_for_timeout(1200)
    gp.mouse.click(583, 280)  # its ... button
    gp.wait_for_timeout(1300)
    shot(gp, out, "b4_tile_menu")
    gp.mouse.click(633, 345)  # Remove
    gp.wait_for_timeout(1500)
    gp.mouse.move(300, 700)
    gp.wait_for_timeout(900)
    shot(gp, out, "b5_after_remove")
    ok = icons_match(rec, "tiles_removed", gp, sub(SLOTS3, [0, 2]), sub(R_3_AFTER_REMOVE, [0, 2])) \
        and white_tile(gp, SLOTS3[1])
    if ok:
        rec["steps"].append("first tile (Day 1 Slides) removed")
    else:
        rec["flags"].append("after Remove the tiles are not [Demo, HGS, Add]")
    return ok


def run_user(browser, n, pwd, verify):
    user = f"{PREFIX}{n}"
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

        if "Start - Complete" in pg.inner_text("body"):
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

        with ctx.expect_page(timeout=60000) as pi:
            pg.get_by_text("Web desktop").first.click()
        gp = pi.value
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
        gp.bring_to_front()
        gp.wait_for_selector("canvas", timeout=90000)
        if not frame_ok(gp):
            rec["flags"].append(f"page size is {gp.evaluate('[innerWidth, innerHeight]')}, expected [1360, 800]")
            return rec
        log(f"[{n}] web desktop open, waiting for Edge")

        t0 = time.time()
        edge_ok = False
        while time.time() - t0 < 100:
            gp.wait_for_timeout(4000)
            if edge_visible(gp):
                edge_ok = True
                break
        if not edge_ok:
            log(f"[{n}] Edge not open, starting it from the desktop icon")
            gp.mouse.dblclick(37, 552)
            rec["steps"].append("opened Edge from desktop icon")
            t0 = time.time()
            while time.time() - t0 < 40:
                gp.wait_for_timeout(4000)
                if edge_visible(gp):
                    edge_ok = True
                    break
        shot(gp, out, "b0_edge_wait")
        if not edge_ok:
            rec["flags"].append("Edge never appeared")
            return rec
        gp.wait_for_timeout(2500)

        state = page_state(rec, gp, out)
        if state is None:
            rec["flags"].append("New tab page matched none of the expected tile layouts, nothing was changed")
            return rec
        rec["steps"].append(f"start layout {state}")
        if state == "A":
            if not add_shortcut(rec, gp, out):
                return rec
            state = "B"
        if state == "B":
            remove_first_tile(rec, gp, out)
        else:
            rec["steps"].append("already complete, nothing to change")

        gp.mouse.click(1337, 20)  # close Edge so the profile is saved
        gp.wait_for_timeout(2500)
        shot(gp, out, "c0_edge_closed")

        if verify:
            gp.mouse.dblclick(37, 552)  # reopen Edge from the desktop icon
            gp.wait_for_timeout(9000)
            if infobar_present(gp):
                gp.mouse.click(1336, 136)
                gp.wait_for_timeout(1200)
            gp.mouse.move(300, 700)
            gp.wait_for_timeout(500)
            shot(gp, out, "v1_reopened")
            if icons_match(rec, "persisted_after_reopen", gp, sub(SLOTS3, [0, 2]), sub(R_3_AFTER_REMOVE, [0, 2])) \
                    and white_tile(gp, SLOTS3[1]):
                rec["steps"].append("shortcut persisted after closing and reopening Edge")
            else:
                rec["flags"].append("tiles after reopening Edge do not match")
            gp.mouse.click(679, 294)  # open the HGS tile to read the URL
            gp.wait_for_timeout(7000)
            shot(gp, out, "v2_hgs_opened")
            gp.mouse.click(1337, 20)
            gp.wait_for_timeout(2000)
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
    global LOGIN, NAME, LINK, PREFIX, SH
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("users", nargs="+", help="two-digit user numbers, e.g. 06 07 08")
    ap.add_argument("--prefix", default=PREFIX, help="login id prefix; the user number is appended")
    ap.add_argument("--login-url", default=LOGIN)
    ap.add_argument("--name", default=NAME, help="name of the New tab shortcut")
    ap.add_argument("--link", default=LINK, help="URL of the New tab shortcut")
    ap.add_argument("--verify", action="store_true",
                    help="after setup close and reopen Edge, confirm the tile persisted and open it")
    ap.add_argument("--pos", default="40,40", help="Chrome window position X,Y (use different ones per lane)")
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d-%H%M%S"))
    a = ap.parse_args()
    LOGIN, NAME, LINK, PREFIX = a.login_url, a.name, a.link, a.prefix
    SH = f"{BASE}/runs/{a.run_id}"
    os.makedirs(SH, exist_ok=True)
    pwd = os.environ["VM_PASS"]
    results = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=False, slow_mo=int(os.environ.get("SLOW", "150")),
                              args=["--window-size=1400,900", f"--window-position={a.pos}"])
        for n in a.users:
            t0 = time.time()
            rec = run_user(b, n, pwd, a.verify)
            rec["seconds"] = int(time.time() - t0)
            results.append(rec)
            with open(f"{SH}/results.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            log(f"[{n}] DONE in {rec['seconds']}s flags={rec['flags'] or 'none'}")
        b.close()
    log("ALL_DONE")
    for r in results:
        log(f"  {r['n']}: {'OK' if not r['flags'] else 'FLAGGED: ' + '; '.join(r['flags'])} ({r['seconds']}s)")


if __name__ == "__main__":
    main()
