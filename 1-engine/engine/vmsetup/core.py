"""Screen primitives, the VM helper (Edge and desktop logic) and lab handling shared by every vmsetup command.

Everything inside the VM is pixel-driven: the remote desktop (Guacamole) is one canvas, so there is no DOM to select.
All coordinates are page pixels at a fixed 1360x800 viewport and belong to one Windows + Edge image (see README, "Limits").
"""
import fcntl, io, json, os, re, time
from contextlib import contextmanager

from PIL import Image, ImageChops, ImageStat

VIEW = (1360, 800)

# ---- regions in page px (viewport 1360x800) ------------------------------------------------------
B_EDGE_CTRL = (1230, 3, 1360, 38)       # Edge window buttons top right: tells "Edge is open and maximized"
B_FAV = (180, 84, 720, 108)             # favorites bar (empty state shows the "Import favorites" hint)
B_TABS = (290, 2, 1060, 38)             # tab strip to the right of the first tab (empty = one tab)
B_ICONS = (0, 0, 170, 620)              # desktop icon column
B_LEAVE = (465, 95, 600, 125)           # "Leave site?" prompt title
B_RESTORE = (975, 92, 1275, 125)        # Edge "Restore pages" bubble title
B_DIALOG_TITLE = (530, 352, 700, 380)   # New tab page "Add a website" dialog title
B_WINDOWED = (940, 18, 1050, 42)        # title bar of a non-maximized Edge window
B_TASKBAR = (150, 762, 240, 798)        # pinned taskbar icons (loaded = the VM is ready)

B_TASKBAR_ICONS = (150, 764, 300, 798)  # File Explorer, Chrome / Edge icons
B_TILE_ICON = (577, 276, 613, 311)      # reference box of a shortcut tile's icon (a tile at x is compared as x-18..x+18)

# New tab page tiles: with n tiles (the last one is "Add shortcut") tile k sits at x = 680 - 42.5*(n-1) + 85*k, y = 294
TILE_Y = 294
TILE_STEP = 85.0


def tile_x(n_tiles, k):
    return 680 - 42.5 * (n_tiles - 1) + TILE_STEP * k


class Abort(Exception):
    pass


_SECRETS = set()


def register_secret(value):
    """Remember a value (the VM password) that must never appear in a log line or a stored result."""
    if value:
        _SECRETS.add(str(value))


def redact(text):
    """Replace every registered secret in text with ***. Playwright puts the argument of fill() into its error messages."""
    t = str(text)
    for s in _SECRETS:
        t = t.replace(s, "***")
    return t


def log(*a):
    print(redact(" ".join(str(x) for x in a)), flush=True)


# ---- reference images --------------------------------------------------------------------------------
GENERIC_REFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "refs")
_JOB = {"dir": None}
_REF = {}
LEARN = {"on": False}  # `vmsetup run --learn`: a gate whose reference image is missing learns it from the settled screen


def configure(job_dir):
    """Point the module at one job folder (holds recipe.json, refs/, state/, runs/)."""
    _JOB["dir"] = os.path.abspath(job_dir)
    _REF.clear()


def job_dir():
    if not _JOB["dir"]:
        raise RuntimeError("core.configure(job_dir) was not called")
    return _JOB["dir"]


def job_path(*p):
    return os.path.join(job_dir(), *p)


def ref_exists(name):
    return os.path.exists(job_path("refs", f"{name}.png")) or os.path.exists(os.path.join(GENERIC_REFS, f"{name}.png"))


def refimg(name):
    if name not in _REF:
        for d in (job_path("refs"), GENERIC_REFS):
            p = os.path.join(d, f"{name}.png")
            if os.path.exists(p):
                _REF[name] = Image.open(p).convert("RGB")
                break
        else:
            raise FileNotFoundError(f"reference image {name}.png not found in the job's refs/ or the engine's generic refs")
    return _REF[name]


def crop(im, box):
    s = im.width / 1360.0
    c = im.crop(tuple(int(round(v * s)) for v in box)).convert("RGB")
    return c.resize((box[2] - box[0], box[3] - box[1]))


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]


def masked_copy(im, boxes):
    """Black image of the same size with only the given regions kept: reference images carry nothing but what a check reads."""
    s = im.width / 1360.0
    out = Image.new("RGB", im.size, (0, 0, 0))
    for box in boxes:
        b = tuple(int(round(v * s)) for v in box)
        out.paste(im.convert("RGB").crop(b), b[:2])
    return out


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


# ---- progress and abort bookkeeping -------------------------------------------------------------------
@contextmanager
def clip_lock():
    """The VM clipboard is shared by the browser session of this Mac: only one lane may copy then paste at a time."""
    os.makedirs(job_path("state"), exist_ok=True)
    with open(job_path("state", "clipboard.lock"), "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def load_state(n):
    p = job_path("state", f"vm{n}.json")
    if not os.path.exists(p):
        return {}
    with open(p) as fh:
        return json.load(fh)


def save_state(n, st):
    os.makedirs(job_path("state"), exist_ok=True)
    with open(job_path("state", f"vm{n}.json"), "w") as fh:
        json.dump(st, fh, indent=1)


def note_gate_fail(run_dir, tag):
    """The same gate failing on 3 VMs means the recipe or a reference is wrong: write ABORT so the other lanes stop."""
    p = f"{run_dir}/gatefails.txt"
    with open(p, "a") as fh:
        fh.write(tag + "\n")
    with open(p) as fh:
        tags = fh.read().split()
    if tags.count(tag) >= 3:
        with open(f"{run_dir}/ABORT", "w") as fh:
            fh.write(f"gate {tag} failed on 3 VMs\n")


def aborted(run_dir):
    return os.path.exists(f"{run_dir}/ABORT")


# ---- the VM helper -------------------------------------------------------------------------------------
class VM:
    def __init__(self, gp, out, rec, run_dir):
        self.gp, self.out, self.rec, self.run_dir = gp, out, rec, run_dir

    # ---- low level
    def _retry(self, fn):
        """A busy machine (six lanes at once) sometimes makes Playwright's screenshot time out while it waits for fonts: try again."""
        for attempt in range(3):
            try:
                return fn()
            except Exception as e:
                if attempt == 2 or "Timeout" not in type(e).__name__ + str(e):
                    raise
                self.gp.wait_for_timeout(2500)

    def img(self):
        return Image.open(io.BytesIO(self._retry(lambda: self.gp.screenshot())))

    def shot(self, name):
        path = f"{self.out}/{name}.png"
        self._retry(lambda: self.gp.screenshot(path=path))
        return path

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
        # native Edge menus only highlight an item after real pointer movement over it: approach, pause, press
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
        # single keys only: a chord such as Control+A can leave Control stuck inside the VM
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

    # ---- checks
    def d(self, box, ref, refbox=None, im=None):
        im = im or self.img()
        return diff(crop(im, box), crop(refimg(ref), refbox or box))

    def gate(self, tag, box, ref, thr=10, timeout=0, refbox=None, soft=False, prep=None):
        """Pass when the region matches the reference closely enough, retrying until timeout. A hard failure saves a screenshot
        named fail_<tag>.png and counts towards the run-wide ABORT; soft=True just returns False."""
        if LEARN["on"] and not ref_exists(ref):
            return self.learn(tag, refbox or box, ref, prep)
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
                log(f"  [{self.rec['n']}] gate {tag}: {v:.1f} FAILED -> {self.shot('fail_' + tag)}")
                note_gate_fail(self.run_dir, tag)
                return False
            self.wait(2000)

    def learn(self, tag, region, ref, prep=None, timeout=40):
        """Learn mode: wait until the region stops changing, save it as refs/<ref>.png (only that region is kept) and the full screen
        as learned_<ref>.png for a person to check. The learned reference is only as good as the screen at that moment."""
        t0 = time.time()
        prev = None
        while True:
            if prep:
                prep()
            im = self.img()
            cur = crop(im, region)
            if prev is not None and diff(cur, prev) < 1.5:
                break
            prev = cur
            if time.time() - t0 > timeout:
                break
            self.wait(3000)
        os.makedirs(job_path("refs"), exist_ok=True)
        masked_copy(im, [tuple(region)]).save(job_path("refs", f"{ref}.png"), optimize=True)
        _REF.pop(ref, None)
        path = self.shot(f"learned_{ref}")
        self.rec["checks"][tag] = "learned"
        log(f"  [{self.rec['n']}] gate {tag}: LEARNED reference {ref}.png from this screen, check it: {path}")
        return True

    def need(self, tag, *a, **k):
        if not self.gate(tag, *a, **k):
            raise Abort(f"gate {tag} failed")

    # ---- Edge state
    def edge_visible(self):
        return self.d(B_EDGE_CTRL, "edge_ntp") < 14

    def single_tab(self):
        return self.d(B_TABS, "edge_ntp") < 5

    def fav_empty(self):
        return self.d(B_FAV, "edge_ntp") < 6

    def dialog_open(self):
        return self.d(B_DIALOG_TITLE, "dialog") < 8

    def taskbar_ready(self):
        return self.d(B_TASKBAR, "taskbar") < 12

    def zoom_icon(self):
        """Edge shows a magnifier in the address bar when the site's zoom is not 100%. Its position depends on the other icons the
        bar shows (about x=1100, or x=1128 when there is one icon fewer to its left), so look at both places."""
        im = self.img()
        if ImageStat.Stat(crop(im, (1088, 50, 1112, 70)).convert("L")).mean[0] < 240:
            return True
        # the icon is a thin line drawing: its box averages just under white, so count its dark pixels (about 49; none on a normal Colab page)
        px = crop(im, (1115, 48, 1142, 72)).convert("L").load()
        return sum(1 for x in range(27) for y in range(24) if px[x, y] < 160) >= 25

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

    def infobar(self):
        im = self.img()
        btn = crop(im, (850, 124, 940, 148))
        r, g, b = ImageStat.Stat(btn).mean[:3]
        band = ImageStat.Stat(crop(im, (595, 127, 810, 146)).convert("L")).mean[0]
        return b > 140 and r < 90 and band > 225

    def clear_infobar(self):
        """Edge's 'default PDF viewer' infobar shifts the tiles down 40 px and can appear a few seconds late."""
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
            self.click(min(cx, 1030) + 89, 327)  # "Close other tabs"; the menu is longer on some page types, then the fallback below runs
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
        """Sites such as Colab ask 'Leave site? Changes you made may not be saved' when their tab is navigated away."""
        for _ in range(3):
            if self.d(B_LEAVE, "leave_dialog") < 8:
                self.click(792, 203)  # Leave
                self.wait(2000)
            else:
                return

    def omnibox_focused(self):
        """True when Edge's address bar has focus: the blue focus ring or selection, or the active (dropdown open) look of an empty bar."""
        reg = self.img().crop((80, 44, 700, 76)).convert("RGB")
        px = reg.load()
        blue = sum(1 for x in range(reg.width) for y in range(reg.height) if px[x, y][2] > 170 and px[x, y][0] < 80 and px[x, y][1] < 150)
        if blue > 400:
            return True
        # an empty address bar with its suggestions dropdown open shows no blue at all, but its search icon sits further right
        return self.d((92, 50, 118, 70), "omnibox_icon_focused") < 12

    def goto(self, url):
        # a click on an address bar that is already focused puts the caret in the text instead of selecting it all,
        # so leave the address bar first (Escape), then click once. Typing into the page instead of the address bar edits
        # the page (a notebook gained a stray cell that way), so never type unless the address bar really has focus.
        self.press("Escape")
        self.wait(300)
        self.press("Escape")
        self.wait(400)
        for attempt in range(3):
            self.click(540, 60)
            self.wait(2500)
            if self.omnibox_focused():
                break
            self.wait(2000)  # a slow VM may still be drawing the focus ring: look again before clicking again
            if self.omnibox_focused():
                break
        else:
            self.shot("fail_address_bar_focus")
            raise Abort("the address bar did not take focus, nothing was typed")
        self.type(url)
        self.press("Enter")
        self.wait(1500)
        self.dismiss_leave()

    def copy_current_url(self):
        """Put the active tab's address on the VM clipboard (address bar, right-click, Copy). Call under clip_lock()."""
        self.click(600, 60)
        self.wait(700)
        self.rclick(600, 60)
        self.wait(1500)
        self.click(660, 287)  # Copy in the address bar's menu
        self.wait(1500)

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
        self.ensure_classic_ntp()

    def ensure_classic_ntp(self):
        """Some profiles get Edge's 'new look' New tab page (smaller tiles, further down): every tile position here assumes the classic one."""
        if self.d((955, 148, 1105, 166), "ntp_classic") < 10:
            return True
        if self.d((1110, 141, 1175, 159), "ntp_newlook") < 10:
            self.click(1203, 150)  # the toggle
            self.wait(6000)
            self.click(1224, 205)  # "We're sad to see you go" popup
            self.wait(1500)
            self.move(300, 700)
            self.wait_stable()
        return self.d((955, 148, 1105, 166), "ntp_classic") < 10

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

    def remove_tile(self, k):
        """Remove tile k (0-based) through its ... menu. The caller checks that it is the right tile first."""
        n = count_tiles(self.img())
        x = tile_x(n, k)
        self.move(300, 650)
        self.wait(500)
        self.move(x, 296)
        self.wait(1200)
        self.click(x + 31, 280)  # the ... button
        self.wait(1500)
        self.click(x + 81, 345)  # Remove
        self.wait(2000)
        self.move(300, 700)
        self.wait(1200)
        return count_tiles(self.img()) == n - 1

    def tile_is(self, k, icon_ref, thr=12):
        """Does tile k show the icon of the given reference (a Drive or Colab icon)? Guards a removal against hitting the wrong tile.
        An icon that is still loading is drawn in grey, so a near match is also accepted when it is clearly closer to this reference
        than to every other tile_icon_* reference."""
        n = count_tiles(self.img())
        x = tile_x(n, k)
        box = (int(round(x - 18)), 276, int(round(x + 18)), 311)
        im = self.img()
        own = self.d(box, icon_ref, refbox=B_TILE_ICON, im=im)
        if own < thr:
            return True
        others = [self.d(box, r, refbox=B_TILE_ICON, im=im) for r in ("tile_icon_colab", "tile_icon_drive") if r != icon_ref]
        return own < 20 and bool(others) and own < 0.6 * min(others)

    # ---- taskbar
    def _icon_stats(self, im, box):
        """(strongly coloured pixels, red pixels) inside box: Chrome's icon has a red segment, Edge's has none, an empty slot has no colour."""
        reg = crop(im, box)
        px = reg.load()
        sat = red = 0
        for x in range(reg.width):
            for y in range(reg.height):
                r, g, b = px[x, y]
                if max(r, g, b) - min(r, g, b) > 60:
                    sat += 1
                    if r > 150 and g < 120 and b < 120:
                        red += 1
        return sat, red

    def taskbar_state(self, edge_open=None):
        """'before' (Chrome is pinned), 'after' (Edge in the first app slot, nothing after it) or 'unknown'.
        Read from the icons themselves, not from a whole-picture match, because the Edge button's highlight differs between accounts."""
        im = self.img()
        n2, red2 = self._icon_stats(im, (207, 768, 233, 792))   # first app slot: Chrome when pinned, else Edge
        n3, _ = self._icon_stats(im, (255, 768, 281, 792))      # next slot: Edge's running icon next to a pinned Chrome
        if n2 >= 150 and red2 >= 40:
            return "before"
        if n2 >= 150 and red2 < 10 and n3 < 150:
            return "after"
        return "unknown"

    def fix_taskbar(self):
        """Pin Microsoft Edge to the taskbar and unpin Google Chrome. Edge must be open: a running Edge offers 'Pin to taskbar'.
        Each right-click menu is checked before anything in it is clicked."""
        st = self.taskbar_state()
        if st == "unknown":
            self.shot("fail_taskbar_state")
            raise Abort("the taskbar looks neither like Chrome+Edge nor like Edge alone: left untouched")
        edge_x = 268 if st == "before" else 219  # Edge's running icon sits after Chrome's, or takes Chrome's slot when Chrome is not pinned
        dx = edge_x - 268
        self.move(300, 650)
        self.wait(800)
        self.rclick(edge_x, 780)
        self.wait(3000)
        if self.d((150 + dx, 696, 262 + dx, 714), "menu_pin_edge", refbox=(150, 696, 262, 714)) < 10:
            self.click(217 + dx, 705)  # "Pin to taskbar"
            self.wait(3000)
            self.rec["steps"].append("pinned Edge to the taskbar")
        else:
            self.press("Escape")  # no "Pin to taskbar" offered: Edge is already pinned (checked again after Edge is closed)
            self.wait(1500)
            self.rec["steps"].append("Edge's taskbar menu offered no 'Pin to taskbar': assumed already pinned")
        self.move(700, 500)
        self.wait(1500)
        if st == "before":
            self.rclick(219, 780)  # Chrome's pinned icon
            self.wait(3000)
            if not self.gate("menu_unpin_chrome", (105, 728, 242, 746), "menu_unpin_chrome", thr=10, timeout=6, soft=True):
                self.press("Escape")
                self.shot("fail_unpin_menu")
                raise Abort("Chrome's taskbar menu did not show 'Unpin from taskbar'")
            self.click(183, 737)
            self.wait(3500)
            self.move(700, 500)
            self.wait(2000)
        return self.taskbar_state()

    def reduce_tiles(self, keep=1):
        """Remove shortcut tiles until only 'keep' tiles are left (keep=1 is just 'Add shortcut')."""
        for _ in range(12):
            n = count_tiles(self.img())
            if n <= keep:
                return n
            x1 = tile_x(n, 0)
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

    def open_dialog(self, x):
        for attempt in range(4):
            self.move(300, 650)
            self.wait(500)
            self.click(x, TILE_Y)
            self.wait(2000)
            if self.dialog_open():
                return True
            self.shot(f"dialog_missing_{attempt}")
        return False

    def add_tile(self, name, url=None, paste=False):
        """Add one New tab page shortcut. paste=True pastes the VM clipboard into the URL field instead of typing url."""
        target = count_tiles(self.img()) + 1
        for attempt in range(4):
            n = count_tiles(self.img())
            if n == target:
                return True
            ok = self.open_dialog(tile_x(n, n - 1))  # Add shortcut is the last tile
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

    def open_item(self, x, y, tag, box, ref, thr, timeout, prep=None, final_soft=False):
        """Double-click an item in a web file list; if it only got selected, a single click plus Enter opens it."""
        self.dbl(x, y)
        self.move(700, 620)  # a hovered row is tinted grey, which would fail the check
        self.wait(800)
        if self.gate(tag, box, ref, thr=thr, timeout=9, soft=True, prep=prep):
            return True
        self.click(x, y)
        self.wait(700)
        self.press("Enter")
        self.move(700, 620)
        return self.gate(tag, box, ref, thr=thr, timeout=timeout, prep=prep, soft=final_soft)

    # ---- desktop
    def desk_state(self, desktop):
        """Name of the desktop layout on screen: one of desktop['states'] names, 'final', or 'unknown'."""
        im = self.img()
        for s in desktop.get("states", []):
            if self.d(tuple(s.get("box", B_ICONS)), s["ref"], im=im) < s.get("thr", 6):
                return s["name"]
        f = desktop["final"]
        if self.d(tuple(f.get("box", B_ICONS)), f["ref"], im=im) < f.get("thr", 6):
            return "final"
        return "unknown"


# ---- lab handling ---------------------------------------------------------------------------------------
STATUS_RE = re.compile(r"(Start|Stop)\s*-\s*[A-Za-z]+[^\n]*")


def lab_status(pg):
    m = STATUS_RE.search(pg.inner_text("body"))
    return m.group(0).strip() if m else "unknown"


def login_to_lab(lab, user, pwd, portal):
    lab.goto(portal["login_url"], wait_until="networkidle", timeout=60000)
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


def start_lab(lab, rec):
    body = lab.inner_text("body")
    if "Start - Complete" in body:
        return
    btn = lab.get_by_role("button", name=re.compile(r"^\s*Start\s*$"))
    if btn.count() != 1:
        notice = re.search(r"[^\n]*(not started|please retry|unavailable|quota|limit)[^\n]*", body, re.I)
        said = f"; the portal says: {notice.group(0).strip()!r}" if notice else ""
        raise Abort(f"the lab page has {btn.count()} Start button(s), expected 1 (status {lab_status(lab)!r}){said}")
    btn.first.click()
    t0 = time.time()
    while "Start - Complete" not in lab.inner_text("body"):
        if time.time() - t0 > 480:
            raise Abort("lab did not start within 480 s")
        lab.wait_for_timeout(5000)
    rec["steps"].append(f"lab started in {int(time.time() - t0)}s")


def open_web_desktop(ctx, lab, rec):
    for attempt in range(3):
        with ctx.expect_page(timeout=60000) as pi:
            lab.get_by_text("Web desktop").first.click()
        gp = pi.value
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://wae.nuvepro.com")
        try:
            gp.wait_for_function("() => [...document.querySelectorAll('canvas')].some(c => c.width > 100)", timeout=75000)
            if gp.evaluate("[innerWidth, innerHeight]") != list(VIEW):
                raise Abort(f"page size is not {VIEW[0]}x{VIEW[1]}")
            return gp
        except Abort:
            raise
        except Exception:
            rec["steps"].append(f"web desktop did not render (attempt {attempt + 1})")
            try:
                gp.close()
            except Exception:
                pass
    raise Abort("the web desktop never rendered")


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


@contextmanager
def lab_session(browser, n, pwd, recipe, rec, out, run_dir, stop_at_end=True):
    """Log in, start the lab, open the web desktop; yield (VM, lab_page). The lab is stopped (with retries) on the way out,
    whatever happened inside: a network hiccup must not leave a lab running."""
    portal = recipe["portal"]
    user = f"{portal['user_prefix']}{n}"
    register_secret(pwd)
    os.makedirs(out, exist_ok=True)
    ctx = browser.new_context(viewport={"width": VIEW[0], "height": VIEW[1]}, device_scale_factor=1)
    lab = gp = None
    try:
        lab = ctx.new_page()
        log(f"[{n}] login")
        login_to_lab(lab, user, pwd, portal)
        rec["obs_lab_before"] = lab_status(lab)
        start_lab(lab, rec)
        log(f"[{n}] lab running")
        gp = open_web_desktop(ctx, lab, rec)
        v = VM(gp, out, rec, run_dir)
        v.t_session = time.time()
        v.wait(8000)
        v.shot("00_start")
        yield v, lab
    except BaseException:
        try:
            (gp or lab).screenshot(path=f"{out}/zz_error.png")
        except Exception:
            pass
        raise
    finally:
        if lab is not None and stop_at_end:
            for attempt in range(4):
                try:
                    stop_lab(lab, rec)
                    break
                except Exception as e:
                    rec["steps"].append(f"stop attempt {attempt + 1} failed: {type(e).__name__}")
                    time.sleep(10)
            else:
                rec["flags"].append("could not stop the lab after 4 attempts")
        rec["lab_after_status"] = str(rec.get("lab_after", ""))
        try:
            ctx.close()
        except Exception:
            pass


def open_edge_from_desktop(v, desktop, rec):
    """Open Edge from its desktop icon (position depends on the layout the desktop is in)."""
    ds = v.desk_state(desktop)
    t0 = time.time()
    while ds == "unknown" and time.time() - t0 < 100:  # a slow VM may still be drawing its desktop (black, no icons yet)
        v.wait(4000)
        ds = v.desk_state(desktop)
    icon = None
    if ds == "final":
        icon = desktop["final"].get("edge_icon")
    else:
        for s in desktop.get("states", []):
            if s["name"] == ds:
                icon = s.get("edge_icon")
    if icon is None:
        v.shot("desk_unknown")
        raise Abort("Edge is closed and the desktop does not match a known layout")
    # a freshly started VM can still be loading its taskbar: wait for the pinned icons, then retry the double-click
    t0 = time.time()
    while not v.taskbar_ready() and time.time() - t0 < 90:
        v.wait(3000)
    for attempt in range(3):
        v.dbl(*icon)
        t0 = time.time()
        while time.time() - t0 < 40:
            if v.edge_visible():
                rec["steps"].append("opened Edge from the desktop icon")
                return
            # Edge can come up in a small, non-maximized window on some VMs: maximize it
            if v.d(B_WINDOWED, "edge_windowed") < 14:
                v.click(993, 30)
                v.wait(3000)
                continue
            v.wait(3000)
    v.shot("edge_not_open")
    raise Abort("Edge did not open")
