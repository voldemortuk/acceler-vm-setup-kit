"""Nuvepro CloudLabs Windows VM: bring one VM to the v2 target state, then stop its lab.

v2 target (see README): Edge with ONE New tab, two shortcuts ("HGS FDE Accelerator Content Folder" -> Learner Shared folder,
"Day 2 - Demo | RAG" -> this VM account's own copy of RAG_Demo.ipynb renamed "Day 2 - RAG_Demo.ipynb"), an empty favorites bar,
Edge closed, desktop = Recycle Bin / VS Code / Edge stacked at the top left, lab stopped.

example: VM_PASS=... python -I vmv2.py 04 05
Run many VMs in parallel with run_v2.py. Password only from the VM_PASS environment variable.
Every destructive step is gated on a pixel check against refs/v2 (taken from the user's reference VMs); a failed gate stops that VM
(the lab is still stopped) and is reported. A per-VM progress file in state/ prevents a second "Copy to Drive" on a rerun.
"""
import argparse, fcntl, io, json, os, re, sys, time
from contextlib import contextmanager
from playwright.sync_api import sync_playwright
from PIL import Image, ImageChops, ImageStat

BASE = os.path.dirname(os.path.abspath(__file__))
REFS = f"{BASE}/refs/v2"
STATE = f"{BASE}/state"
LOGIN = "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"
PREFIX = "unowindowsnovuser"
FOLDER_NAME = "HGS FDE Accelerator Content Folder"
FOLDER_URL = "https://drive.google.com/drive/u/0/folders/1quYsT0Oo_dcSPxZ-15k-DMfhe2WL9lMb"
DEMO_NAME = "Day 2 - Demo | RAG"
COPY_NAME = "Day 2 - RAG_Demo.ipynb"
# the original notebook has the same Drive file id for every account (read off screenshots, so try the 0/O reading both ways)
COLAB_ORIG_IDS = ["1TFGrS2TV3ACGh-rBTARmN3A0pYb-jf8V", "1TFGrS2TV3ACGh-rBTARmN3AOpYb-jf8V"]

# regions in page px (viewport 1360x800)
B_EDGE_CTRL = (1230, 3, 1360, 38)
B_FAV = (180, 84, 720, 108)
B_TABS = (290, 2, 1060, 38)
B_DAY2 = (330, 312, 560, 342)          # the file name in the Day 2 folder ("RAG_Demo.ipynb")
B_COLAB_BTN = (400, 150, 540, 180)
B_COLAB_TITLE = (70, 88, 480, 118)
B_COPY_TITLE = (70, 88, 330, 118)
B_ICONS = (0, 0, 170, 620)
B_DRIVE_PANEL = (1020, 268, 1280, 296)   # "Details | Activity" tabs of Drive's right-hand details panel
B_LEAVE = (465, 95, 600, 125)           # Colab "Leave site?" prompt title
B_RESTORE = (975, 92, 1275, 125)         # Edge "Restore pages" bubble title
B_DIALOG_TITLE = (530, 352, 700, 380)   # "Add a website"
B_TILE1 = (577, 276, 613, 311)   # first tile when there are 3 tiles (Drive icon)
B_TILE2 = (662, 276, 698, 311)   # second tile when there are 3 tiles (Colab icon)


class Abort(Exception):
    pass


def log(*a):
    print(*a, flush=True)


_REF = {}


def refimg(name):
    if name not in _REF:
        _REF[name] = Image.open(f"{REFS}/{name}.png").convert("RGB")
    return _REF[name]


def crop(im, box):
    s = im.width / 1360.0
    c = im.crop(tuple(int(round(v * s)) for v in box)).convert("RGB")
    return c.resize((box[2] - box[0], box[3] - box[1]))


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]


def count_tiles(im):
    """Number of shortcut tiles including 'Add shortcut', found from the dark '+' glyph of the Add tile.
    (Counting white squares fails on bright wallpapers.) Falls back to counting white squares."""
    s = im.width / 1360.0
    g = im.convert("L")
    px = g.load()

    def L(x, y):
        return px[int(round(x * s)), int(round(y * s))]

    found = []
    for cx in range(560, 1060):
        if not (L(cx, 293) < 110 and L(cx, 288) < 110 and L(cx, 298) < 110 and L(cx - 5, 293) < 110 and L(cx + 5, 293) < 110):
            continue
        if all(L(x, y) >= 240 for x, y in ((cx - 4, 288), (cx + 4, 288), (cx - 4, 298), (cx + 4, 298), (cx - 10, 293), (cx + 10, 293))):
            found.append(cx)
    if found:
        cx = sum(found) / len(found)
        return max(1, int(round((cx - 680) / 42.5)) + 1)
    y = int(round(281 * s))
    runs = run = 0
    minrun = int(20 * s)
    for x in range(int(300 * s), int(1060 * s)):
        if px[x, y] >= 238:
            run += 1
        else:
            if run >= minrun:
                runs += 1
            run = 0
    if run >= minrun:
        runs += 1
    return runs


@contextmanager
def clip_lock():
    os.makedirs(STATE, exist_ok=True)
    with open(f"{STATE}/clipboard.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


class VM:
    def __init__(self, gp, out, rec, run_dir):
        self.gp, self.out, self.rec, self.run_dir = gp, out, rec, run_dir

    # ---- low level -----------------------------------------------------------
    def img(self):
        return Image.open(io.BytesIO(self.gp.screenshot()))

    def shot(self, name):
        self.gp.screenshot(path=f"{self.out}/{name}.png")

    def wait(self, ms):
        self.gp.wait_for_timeout(ms)

    def move(self, x, y):
        self.gp.mouse.move(x, y)

    def _press(self, btn):
        self.gp.mouse.down(button=btn)
        self.wait(90)
        self.gp.mouse.up(button=btn)
        self.wait(130)

    def click(self, x, y, btn="left", times=1):
        # native Edge menus only highlight an item after real pointer movement over it
        self.gp.mouse.move(x - 8, y - 6)
        self.wait(250)
        self.gp.mouse.move(x, y)
        self.wait(500)
        for _ in range(times):
            self._press(btn)

    def rclick(self, x, y):
        self.click(x, y, "right")

    def dbl(self, x, y):
        self.click(x, y, "left", 2)

    def type(self, text):
        self.gp.keyboard.type(text, delay=45)

    def press(self, key, times=1):
        for _ in range(times):
            self.gp.keyboard.press(key)

    def drag(self, x0, y0, x1, y1):
        self.gp.mouse.move(x0 - 6, y0 - 4)
        self.wait(250)
        self.gp.mouse.move(x0, y0)
        self.wait(500)
        self.gp.mouse.down()
        self.wait(250)
        for i in range(1, 25):
            self.gp.mouse.move(x0 + (x1 - x0) * i / 24, y0 + (y1 - y0) * i / 24)
            self.wait(40)
        self.wait(400)
        self.gp.mouse.up()
        self.wait(900)

    # ---- checks ---------------------------------------------------------------
    def d(self, box, ref, refbox=None, im=None):
        im = im or self.img()
        return diff(crop(im, box), crop(refimg(ref), refbox or box))

    def gate(self, tag, box, ref, thr=10, timeout=0, refbox=None, soft=False, prep=None):
        t0 = time.time()
        while True:
            if prep:
                prep()
            v = self.d(box, ref, refbox)
            if v < thr:
                self.rec["checks"][tag] = round(v, 1)
                log(f"  [{self.rec['n']}] gate {tag}: {v:.1f} ok")
                return True
            if time.time() - t0 >= timeout:
                self.rec["checks"][tag] = round(v, 1)
                if soft:
                    return False
                log(f"  [{self.rec['n']}] gate {tag}: {v:.1f} FAILED")
                self.shot(f"fail_{tag}")
                note_gate_fail(self.run_dir, tag)
                return False
            self.wait(2000)

    def rename_copy(self):
        self.clear_colab_banner()
        self.click(200, 102)
        self.wait(900)
        self.press("End")
        self.press("Backspace", 30)
        self.type(COPY_NAME)
        self.press("Enter")
        self.wait(2500)
        self.click(800, 102)  # click away so the title box loses its focus ring
        self.wait(1500)
        ok = self.gate("colab_renamed", B_COPY_TITLE, "colab_renamed", thr=6, timeout=15, prep=self.prep_any)
        if ok:
            # the rename on its own is NOT written to Drive; File > Save commits it
            self.click(90, 130)  # File
            self.wait(1500)
            self.click(105, 634)  # Save
            self.wait(7000)
        return ok

    def open_item(self, x, y, tag, box, ref, thr, timeout, prep=None, final_soft=False):
        """Double-click an item in Drive; if it only got selected, press Enter, which opens the selected item."""
        self.dbl(x, y)
        self.move(700, 620)  # a hovered row is tinted grey, which would fail the check
        self.wait(800)
        if self.gate(tag, box, ref, thr=thr, timeout=9, soft=True, prep=prep):
            return True
        # the double-click may have been dropped: select the row with a single click, then Enter opens it
        self.click(x, y)
        self.wait(700)
        self.press("Enter")
        self.move(700, 620)
        return self.gate(tag, box, ref, thr=thr, timeout=timeout, prep=prep, soft=final_soft)

    def find_day2_row(self, timeout=40):
        """y of the 'Day 2 | ... | RAG' row in the Learner Shared list (the row order differs between VMs), or None."""
        ref = crop(refimg("learner_shared"), (340, 360, 720, 390))
        t0 = time.time()
        tried_list = False
        while True:
            im = self.img()
            cands = [(diff(crop(im, (340, y0, 720, y0 + 30)), ref), y0 + 15) for y0 in (312, 360)]
            best = min(cands)
            if best[0] < 6:
                self.rec["checks"]["day2_row"] = round(best[0], 1)
                log(f"  [{self.rec['n']}] day2 row at y={best[1]} ({best[0]:.1f}); candidates {[round(c[0], 1) for c in cands]}")
                return best[1]
            if not tried_list and time.time() - t0 > 8:
                tried_list = True  # this account's Drive shows folders as a grid: switch to the list view the references use
                self.click(1146, 179)
                self.wait(2500)
                self.move(900, 600)
                continue
            if time.time() - t0 > timeout:
                self.shot("fail_day2_row")
                note_gate_fail(self.run_dir, "day2_row")
                log(f"  [{self.rec['n']}] day2 row NOT found {[round(c[0], 1) for c in cands]}")
                return None
            self.wait(2000)

    def clear_drive_panel(self):
        """Drive may remember an open details panel, which changes the layout: close it."""
        for _ in range(2):
            if self.d(B_DRIVE_PANEL, "drive_panel") < 8:
                self.click(1264, 177)
                self.wait(1500)
            else:
                return

    def zoom_icon(self):
        """Edge shows a magnifier in the address bar when the site's zoom is not 100%."""
        return ImageStat.Stat(crop(self.img(), (1088, 50, 1112, 70)).convert("L")).mean[0] < 240

    def clear_zoom(self):
        for _ in range(2):
            if not self.zoom_icon():
                return
            self.click(1500, 700)  # focus the page
            self.wait(400)
            self.press("Control+0")  # reset zoom
            self.wait(300)
            self.press("Control")  # make sure the modifier is released in the VM
            self.wait(1800)

    def prep_any(self):
        self.clear_drive_panel()
        self.clear_colab_banner()
        self.clear_zoom()

    def colab_banner(self):
        """Some accounts get a blue 'Colab is now part of Google AI Plans' banner that pushes the page down ~52 px."""
        r, g, b = ImageStat.Stat(crop(self.img(), (800, 92, 1100, 118))).mean[:3]
        return b - r > 20 and b > 235

    def clear_colab_banner(self):
        for _ in range(3):
            if not self.colab_banner():
                return
            self.click(1330, 106)
            self.wait(1500)

    def need(self, tag, *a, **k):
        if not self.gate(tag, *a, **k):
            raise Abort(f"gate {tag} failed")

    def edge_visible(self):
        return self.d(B_EDGE_CTRL, "edge_ntp") < 14

    def desk_state(self):
        im = self.img()
        if self.d(B_ICONS, "desk_original", im=im) < 6:
            return "original"
        if self.d(B_ICONS, "desk_final", im=im) < 6:
            return "final"
        # original layout plus an extra "Your Chrome - Chrome" shortcut next to the Recycle Bin (Edge icon excluded: it may be highlighted)
        if self.d((0, 0, 170, 515), "desk_original_extra", im=im) < 6:
            return "original_extra"
        if self.d(B_ICONS, "desk_partial_vs", im=im) < 6:  # only "Visual Studio 2022" is left of the four shortcuts
            return "partial_vs"
        return "unknown"

    def single_tab(self):
        return self.d(B_TABS, "edge_ntp") < 5

    def fav_empty(self):
        return self.d(B_FAV, "edge_ntp") < 6

    def infobar(self):
        im = self.img()
        s = im.width / 1360.0
        btn = crop(im, (850, 124, 940, 148))
        r, g, b = ImageStat.Stat(btn).mean[:3]
        band = ImageStat.Stat(crop(im, (595, 127, 810, 146)).convert("L")).mean[0]
        return b > 140 and r < 90 and band > 225

    def clear_infobar(self):
        quiet = 0
        for _ in range(7):
            if self.infobar():
                self.click(1336, 136)
                self.wait(1500)
                quiet = 0
            else:
                quiet += 1
                if quiet >= 3:
                    break
                self.wait(1000)

    def active_tab_x(self):
        im = self.img().convert("RGB")
        s = im.width / 1360.0
        px = im.load()
        y = int(round(10 * s))
        start = None
        for x in range(int(45 * s), int(1130 * s) + 1):
            white = x < int(1130 * s) and all(c >= 250 for c in px[x, y][:3])
            if white and start is None:
                start = x
            if not white and start is not None:
                if x - start >= int(60 * s):
                    return int((start + x) / 2 / s)
                start = None
        return 300

    def close_other_tabs(self):
        for _ in range(3):
            if self.single_tab():
                return True
            cx = self.active_tab_x()
            self.move(300, 650)
            self.wait(500)
            self.rclick(cx, 20)
            self.wait(1500)
            self.click(min(cx, 1030) + 89, 327)
            self.wait(3000)
            self.dismiss_leave()
            self.wait(800)
            self.move(300, 700)
            self.wait(800)
        return self.single_tab() or self.close_tabs_by_x()

    def close_tabs_by_x(self):
        """Fallback: close the first tab with its own X until one tab is left (tab width depends on how many are open)."""
        for _ in range(8):
            if self.single_tab():
                return True
            for x in (267, 244, 225, 207):
                self.click(x, 20)
                self.wait(900)
                self.dismiss_leave()
                if self.single_tab():
                    return True
        return self.single_tab()

    def dismiss_leave(self):
        """Colab asks 'Leave site? Changes you made may not be saved' when its tab is navigated away."""
        for _ in range(3):
            if self.d(B_LEAVE, "leave_dialog") < 8:
                self.click(792, 203)  # Leave
                self.wait(2000)
            else:
                return

    def goto(self, url):
        # a click on an address bar that is already focused puts the caret in the text instead of selecting it all,
        # so leave the address bar first (Escape), then click once
        self.press("Escape")
        self.wait(300)
        self.press("Escape")
        self.wait(400)
        self.click(540, 60)
        self.wait(500)
        self.type(url)
        self.press("Enter")
        self.wait(1500)
        self.dismiss_leave()

    def wait_stable(self, timeout=30):
        """The New tab page re-renders (new wallpaper) a few seconds after loading and that wipes an open dialog."""
        t0 = time.time()
        prev, same = None, 0
        while time.time() - t0 < timeout:
            cur = crop(self.img(), (20, 120, 260, 200))
            if prev is not None and diff(cur, prev) < 1.0:
                same += 1
                if same >= 2:
                    return True
            else:
                same = 0
            prev = cur
            self.wait(2500)
        return False

    def to_new_tab_page(self):
        self.goto("edge://newtab")
        self.wait(5000)
        self.click(1256, 105)  # X of an Edge "Restore pages" bubble, harmless if absent
        self.clear_infobar()
        self.click(1161, 269)  # first-run popup "Got it", harmless if absent
        self.wait(600)
        self.move(300, 700)
        self.wait(700)
        self.wait_stable()

    def clear_favorites(self):
        for _ in range(6):
            if self.fav_empty():
                return True
            self.move(300, 650)
            self.wait(500)
            self.rclick(255, 96)
            self.wait(1500)
            self.click(317, 420)  # Delete in the favorite's menu
            self.wait(1800)
            self.move(300, 700)
            self.wait(600)
        return self.fav_empty()

    def reduce_tiles(self):
        for _ in range(8):
            n = count_tiles(self.img())
            if n <= 1:
                return n
            x1 = 680 - 42.5 * (n - 1)
            self.move(300, 650)
            self.wait(400)
            self.move(x1, 296)
            self.wait(900)
            self.click(x1 + 31, 280)  # the ... button
            self.wait(1300)
            self.click(x1 + 81, 345)  # Remove
            self.wait(1500)
            self.move(300, 700)
            self.wait(900)
        return count_tiles(self.img())

    def dialog_open(self):
        return self.d(B_DIALOG_TITLE, "dialog") < 8

    def open_dialog(self, x):
        for attempt in range(4):
            self.move(300, 650)
            self.wait(500)
            self.click(x, 294)
            self.wait(2000)
            if self.dialog_open():
                return True
            self.shot(f"dialog_missing_{attempt}")
        return False

    def add_tile(self, name, url=None, paste=False):
        target = count_tiles(self.img()) + 1
        for attempt in range(4):
            n = count_tiles(self.img())
            if n == target:
                return True
            ok = self.open_dialog(680 + 42.5 * (n - 1))  # Add shortcut is the last tile
            if ok:
                self.click(679, 428)
                self.wait(400)
                ok = self.dialog_open()
            if ok:
                self.type(name)
                ok = self.dialog_open()
            if ok:
                self.press("Tab")
                self.wait(300)
                if paste:
                    self.rclick(679, 504)
                    self.wait(1500)
                    self.click(759, 227)  # Paste in the URL field's menu (the menu opens upward)
                    self.wait(1200)
                else:
                    self.type(url)
                self.wait(600)
                ok = self.dialog_open()
            if ok:
                # Edge's autofill "Saved info" popup can cover the Add button; clicking the dialog title closes it
                self.click(700, 364)
                self.wait(700)
                ok = self.dialog_open()
            if ok:
                self.shot(f"tile_dialog_{n}_{attempt}")
                self.click(606, 560)  # Add
                self.wait(2200)
                self.move(300, 700)
                self.wait(900)
                if count_tiles(self.img()) == target:
                    return True
            self.shot(f"tile_retry_{n}_{attempt}")
            self.to_new_tab_page()  # page re-rendered or the dialog closed: reset and try again
        return count_tiles(self.img()) == target

    def close_edge(self):
        self.move(300, 650)
        self.wait(400)
        self.click(1337, 20)
        self.wait(3000)
        self.dismiss_leave()
        self.wait(800)
        self.move(700, 500)
        self.wait(600)


# ---- progress and abort bookkeeping -------------------------------------------------
def load_state(n):
    p = f"{STATE}/vm{n}.json"
    return json.load(open(p)) if os.path.exists(p) else {}


def save_state(n, st):
    os.makedirs(STATE, exist_ok=True)
    json.dump(st, open(f"{STATE}/vm{n}.json", "w"), indent=1)


def note_gate_fail(run_dir, tag):
    p = f"{run_dir}/gatefails.txt"
    with open(p, "a") as fh:
        fh.write(tag + "\n")
    tags = open(p).read().split()
    if tags.count(tag) >= 3:
        open(f"{run_dir}/ABORT", "w").write(f"gate {tag} failed on 3 VMs\n")


def aborted(run_dir):
    return os.path.exists(f"{run_dir}/ABORT")


# ---- lab handling ---------------------------------------------------------------------
STATUS_RE = re.compile(r"(Start|Stop)\s*-\s*[A-Za-z]+[^\n]*")


def lab_status(pg):
    m = STATUS_RE.search(pg.inner_text("body"))
    return m.group(0).strip() if m else "unknown"


def stop_lab(lab, rec):
    lab.reload(wait_until="networkidle")
    lab.wait_for_timeout(2500)
    st = lab_status(lab)
    t0 = time.time()
    while "InProgress" in st and time.time() - t0 < 240:
        lab.wait_for_timeout(5000)
        st = lab_status(lab)
    if st.startswith("Stop"):
        rec["lab_after"] = st
        return
    btn = lab.get_by_role("button", name=re.compile(r"^\s*Stop\s*$"))
    if btn.count() != 1:
        rec["flags"].append(f"could not stop lab: status {st!r}, Stop buttons {btn.count()}")
        return
    btn.first.click()
    t0 = time.time()
    while not st.startswith("Stop - Complete") and time.time() - t0 < 300:
        lab.wait_for_timeout(5000)
        st = lab_status(lab)
    rec["lab_after"] = st
    if not st.startswith("Stop - Complete"):
        rec["flags"].append(f"lab did not reach Stop - Complete: {st}")


# ---- one VM ---------------------------------------------------------------------------
def run_vm(browser, n, pwd, run_dir, opts):
    user = f"{PREFIX}{n}"
    out = f"{run_dir}/vm{n}"
    os.makedirs(out, exist_ok=True)
    rec = {"n": n, "user": user, "checks": {}, "flags": [], "steps": [], "accept": {}}
    st = load_state(n)
    ctx = browser.new_context(viewport={"width": 1360, "height": 800}, device_scale_factor=1)
    lab = gp = None
    try:
        if aborted(run_dir):
            raise Abort("run aborted before start")
        lab = ctx.new_page()
        log(f"[{n}] login")
        lab.goto(LOGIN, wait_until="networkidle", timeout=60000)
        lab.fill("#sl_userName", user)
        lab.fill("#sl_password", pwd)
        lab.click("#user_sign_in_button")
        lab.wait_for_url("**/dashboard", timeout=45000)
        lab.wait_for_load_state("networkidle")
        if lab.get_by_text("View Lab").count() != 1:
            raise Abort("dashboard: expected exactly one 'View Lab'")
        lab.get_by_text("View Lab").first.click()
        lab.wait_for_url("**/subscriptions/launch**", timeout=45000)
        lab.wait_for_load_state("networkidle")
        lab.wait_for_timeout(2500)
        if "Start - Complete" not in lab.inner_text("body"):
            btn = lab.get_by_role("button", name=re.compile(r"^\s*Start\s*$"))
            if btn.count() != 1:
                raise Abort("Start button not found exactly once")
            btn.first.click()
            t0 = time.time()
            while "Start - Complete" not in lab.inner_text("body"):
                if time.time() - t0 > 480:
                    raise Abort("lab did not start within 480 s")
                lab.wait_for_timeout(5000)
            rec["steps"].append(f"lab started in {int(time.time() - t0)}s")
        log(f"[{n}] lab running")

        gp = None
        for attempt in range(3):
            with ctx.expect_page(timeout=60000) as pi:
                lab.get_by_text("Web desktop").first.click()
            gp = pi.value
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
            try:
                gp.wait_for_function("() => [...document.querySelectorAll('canvas')].some(c => c.width > 100)", timeout=75000)
                break
            except Exception:
                rec["steps"].append(f"web desktop did not render (attempt {attempt + 1})")
                try:
                    gp.close()
                except Exception:
                    pass
                gp = None
        if gp is None:
            raise Abort("the web desktop never rendered")
        if gp.evaluate("[innerWidth, innerHeight]") != [1360, 800]:
            raise Abort("page size is not 1360x800")
        v = VM(gp, out, rec, run_dir)
        t_session = time.time()
        v.wait(8000)
        v.shot("00_start")

        # ---------- Edge ----------
        if not st.get("edge_done"):
            if not v.edge_visible():
                ds = v.desk_state()
                icon = {"original": (37, 552), "final": (37, 240)}.get(ds)
                if icon is None:
                    v.shot("desk_unknown")
                    raise Abort("Edge is closed and the desktop does not match a known layout")
                # a freshly started VM can still be loading its taskbar: wait for the pinned icons, then retry the double-click
                t0 = time.time()
                while v.d((150, 762, 240, 798), "desk_original") > 12 and time.time() - t0 < 90:
                    v.wait(3000)
                opened = False
                for attempt in range(3):
                    v.dbl(*icon)
                    t0 = time.time()
                    while time.time() - t0 < 40:
                        if v.edge_visible():
                            opened = True
                            break
                        # Edge can come up in a small, non-maximized window on some VMs: maximize it
                        if v.d((940, 18, 1050, 42), "edge_windowed") < 14:
                            v.click(993, 30)  # maximize
                            v.wait(3000)
                            continue
                        v.wait(3000)
                    if opened:
                        break
                if not opened:
                    v.shot("edge_not_open")
                    raise Abort("Edge did not open")
                rec["steps"].append("opened Edge from the desktop icon")
            v.wait(2500)
            v.shot("01_edge")

            if not st.get("tile2_done"):
                resumed = False
                if st.get("copy_done"):
                    # an earlier run stopped after making the copy: bring its tab back instead of copying again
                    if v.d(B_RESTORE, "restore_bubble") < 8:
                        v.click(1235, 201)  # Restore
                        v.wait(9000)
                    if v.gate("copy_tab_unnamed", B_COPY_TITLE, "colab_copy", thr=6, timeout=30, soft=True, prep=v.prep_any):
                        if not v.rename_copy():  # the earlier rename was lost when that lab was stopped
                            raise Abort("could not rename the existing copy")
                    elif not v.gate("copy_tab_renamed", B_COPY_TITLE, "colab_renamed", thr=6, timeout=5):
                        raise Abort("a copy already exists but its tab could not be restored: finish by hand")
                    resumed = True
                    rec["steps"].append("resumed from the existing Colab copy")
                else:
                    if not v.close_other_tabs():
                        raise Abort("could not reduce Edge to one tab")
                    v.to_new_tab_page()
                    if count_tiles(v.img()) < 1:
                        v.to_new_tab_page()
                    if count_tiles(v.img()) < 1:
                        raise Abort("New tab page did not load")
                    if not v.clear_favorites():
                        rec["flags"].append("favorites bar not empty")
                    if v.reduce_tiles() != 1:
                        raise Abort("could not remove the old shortcuts")
                    if not v.add_tile(FOLDER_NAME, url=FOLDER_URL):
                        raise Abort("content folder shortcut was not added")
                    st["tile1_done"] = True
                    save_state(n, st)
                    v.shot("02_tile1")
                    rec["steps"].append("old shortcuts removed, content folder shortcut added")
                    if aborted(run_dir):
                        raise Abort("run aborted")

                    # ---------- the per-VM Colab copy ----------
                    x1 = 680 - 42.5 * (count_tiles(v.img()) - 1)
                    v.move(300, 650)
                    v.wait(400)
                    v.click(x1, 294)
                    row = v.find_day2_row(timeout=45)
                    if row is None:
                        raise Abort("could not find the Day 2 folder row in Learner Shared")
                    if not v.open_item(485, row, "day2_folder", B_DAY2, "day2_folder", 6, 30, prep=v.clear_drive_panel):
                        raise Abort("the Day 2 folder did not open")
                    if not v.open_item(394, 327, "colab_original", B_COLAB_BTN, "colab_orig", 8, 45, prep=v.prep_any, final_soft=True):
                        # Drive opened its own preview or nothing: go straight to the notebook's Colab address
                        opened = False
                        for fid in COLAB_ORIG_IDS:
                            v.goto(f"https://colab.research.google.com/drive/{fid}")
                            v.wait(6000)
                            if v.gate("colab_original", B_COLAB_BTN, "colab_orig", thr=8, timeout=40, prep=v.prep_any, soft=True):
                                opened = True
                                rec["steps"].append("opened the original notebook by its Colab address")
                                break
                        if not opened:
                            v.shot("fail_colab_original")
                            note_gate_fail(run_dir, "colab_original")
                            raise Abort("the original RAG_Demo.ipynb did not open in Colab")
                    v.shot("03_colab_original")
                    v.click(471, 164)  # Copy to Drive
                    st["copy_started"] = True
                    save_state(n, st)
                    v.need("colab_copy_opened", B_COPY_TITLE, "colab_copy", thr=6, timeout=50, prep=v.prep_any)
                    st["copy_done"] = True
                    save_state(n, st)
                    if not v.rename_copy():
                        raise Abort("gate colab_renamed failed")
                    v.shot("04_copy_renamed")
                    rec["steps"].append("Colab copy made and renamed")

                # ---------- shortcut to the copy (VM clipboard only, under a lock) ----------
                with clip_lock():
                    v.click(600, 60)
                    v.wait(700)
                    v.rclick(600, 60)
                    v.wait(1500)
                    v.click(660, 287)  # Copy
                    v.wait(1500)
                    v.to_new_tab_page()
                    if count_tiles(v.img()) != 2:
                        v.shot("fail_tiles_before_tile2")
                        rec["checks"]["tiles_before_tile2"] = count_tiles(v.img())
                        raise Abort("New tab page does not show exactly the content folder tile before adding the second")
                    ok = v.add_tile(DEMO_NAME, paste=True)
                if not ok:
                    raise Abort("Day 2 shortcut was not added")
                st["tile2_done"] = True
                save_state(n, st)
                v.shot("05_tile2")
                rec["steps"].append("Day 2 shortcut added")

            # ---------- verify the shortcuts, tidy up, close Edge ----------
            if count_tiles(v.img()) != 3:
                v.to_new_tab_page()
            v.move(300, 650)
            v.wait(400)
            v.click(680, 294)  # open the Day 2 shortcut
            if not v.gate("tile2_opens_copy", B_COPY_TITLE, "colab_renamed", thr=6, timeout=50, prep=v.prep_any):
                raise Abort("the Day 2 shortcut does not open Day 2 - RAG_Demo.ipynb")
            rec["accept"]["tile2_opens_copy"] = True
            v.click(19, 60)  # back
            v.wait(3500)
            v.move(300, 700)
            v.wait(900)
            if count_tiles(v.img()) != 3:
                v.to_new_tab_page()
            if not v.close_other_tabs():
                rec["flags"].append("more than one tab left")
            rec["accept"]["single_tab"] = v.single_tab()
            rec["accept"]["favorites_empty"] = v.fav_empty()
            im = v.img()
            rec["accept"]["tiles_3"] = count_tiles(im) == 3
            rec["accept"]["tile1_icon"] = diff(crop(im, B_TILE1), crop(refimg("edge_ntp"), B_TILE1)) < 14
            rec["accept"]["tile2_icon"] = diff(crop(im, B_TILE2), crop(refimg("edge_ntp"), B_TILE2)) < 14
            v.shot("06_edge_final")
            if not all(rec["accept"].values()):
                rec["flags"].append("acceptance checks failed: " + ", ".join(k for k, ok in rec["accept"].items() if not ok))
            v.close_edge()
            if v.edge_visible():
                raise Abort("Edge did not close")
            st["edge_done"] = True
            save_state(n, st)
            rec["steps"].append("Edge finished and closed")

        # ---------- desktop ----------
        if not st.get("desktop_done") and not aborted(run_dir):
            # Edge sometimes launches itself a minute or two after the session starts and would then catch our clicks
            while time.time() - t_session < 150:
                v.wait(4000)
                if v.edge_visible():
                    v.close_edge()
            if v.edge_visible():
                v.close_edge()
            ds = v.desk_state()
            v.shot("07_desktop_before")
            if ds == "final":
                st["desktop_done"] = True
                save_state(n, st)
                rec["steps"].append("desktop already in the target layout")
            elif ds not in ("original", "original_extra", "partial_vs"):
                rec["flags"].append("desktop layout unknown, left untouched")
            else:
                icons = [(37, 135), (113, 135), (37, 240), (37, 345)]  # Chrome, SSMS, Acrobat, VS 2022
                if ds == "original_extra":
                    icons.append((113, 30))  # "Your Chrome - Chrome"
                if ds == "partial_vs":
                    icons = [(37, 345)]
                for (x, y) in icons:
                    if v.edge_visible():
                        raise Abort("Edge window is up, refusing to press Delete")
                    v.click(x, y)
                    v.wait(700)
                    if v.edge_visible():
                        raise Abort("Edge window appeared, refusing to press Delete")
                    v.press("Delete")
                    v.wait(1800)
                    if v.edge_visible():
                        raise Abort("Edge window appeared during the desktop step")
                v.move(700, 500)
                v.wait(700)
                v.shot("08_after_delete")
                if not v.gate("desk_after_delete", B_ICONS, "desk_after_delete", thr=8):
                    raise Abort("desktop after deleting the four shortcuts does not match the expected layout")
                v.drag(37, 448, 37, 135)  # VS Code up
                v.drag(37, 552, 37, 240)  # Edge up
                v.click(700, 500)
                v.wait(900)
                v.shot("09_desktop_final")
                if v.gate("desk_final", B_ICONS, "desk_final", thr=8):
                    st["desktop_done"] = True
                    save_state(n, st)
                    rec["steps"].append("desktop cleaned and arranged")
                else:
                    rec["flags"].append("desktop final layout does not match")
        rec["accept"]["desktop_final"] = bool(st.get("desktop_done"))
    except Abort as e:
        rec["flags"].append(str(e))
    except Exception as e:
        rec["flags"].append(f"exception: {type(e).__name__}: {str(e)[:200]}")
        try:
            (gp or lab).screenshot(path=f"{out}/zz_error.png")
        except Exception:
            pass
    finally:
        if lab is not None:
            for attempt in range(4):  # a network hiccup must not leave a lab running
                try:
                    stop_lab(lab, rec)
                    break
                except Exception as e:
                    rec["steps"].append(f"stop attempt {attempt + 1} failed: {type(e).__name__}")
                    time.sleep(10)
            else:
                rec["flags"].append("could not stop the lab after 4 attempts")
        rec["accept"]["lab_stopped"] = str(rec.get("lab_after", "")).startswith("Stop")
        try:
            ctx.close()
        except Exception:
            pass
    return rec


def main():
    global PREFIX
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("users", nargs="+")
    ap.add_argument("--prefix", default=PREFIX)
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d-%H%M%S"))
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    PREFIX = a.prefix
    run_dir = f"{BASE}/runs/v2-{a.run_id}"
    os.makedirs(run_dir, exist_ok=True)
    pwd = os.environ["VM_PASS"]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=not a.headed)
        for n in a.users:
            t0 = time.time()
            rec = run_vm(b, n, pwd, run_dir, {})
            rec["seconds"] = int(time.time() - t0)
            with open(f"{run_dir}/results.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            ok = not rec["flags"] and all(rec["accept"].values())
            log(f"[{n}] DONE in {rec['seconds']}s {'OK' if ok else 'FLAGGED'} accept={rec['accept']} flags={rec['flags'] or 'none'}")
        b.close()
    log("ALL_DONE")


if __name__ == "__main__":
    main()
