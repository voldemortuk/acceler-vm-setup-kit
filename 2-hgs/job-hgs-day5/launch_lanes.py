"""Day 5 dev-env launcher: headless, up to 6 VMs at once. Playwright only.

usage: VM_PASS=... python launch_lanes.py launch 02 03 04 ...
       VM_PASS=... python launch_lanes.py check  02 03 04 ...

launch: start the lab, open the web desktop, open cmd, install Git if missing, start day5_setup.sh detached.
check : open cmd and print the STEP lines of ~/day5.log, screenshot only.
The lab is left running in both modes. Screenshots go to job-hgs-day5/runs/lanes/vmNN_*.png.
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "runs", "lanes")
STATE = os.path.join(HERE, "state")
PORTAL = {"login_url": "https://cloudlabs.nuvepro.com/company/UpwardandOnward/home"}
PREFIX = "unowindowsnovuser"
MAX_LANES = 6
STAGGER = 12

GIT_URL = "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe"
SCRIPT_URL = "https://drive.usercontent.google.com/download?id=1vrIVkE-oetTDV2M6zqu7jQOVwBP7Lcl9&export=download&confirm=t"
BASH = r'"C:\Program Files\Git\bin\bash.exe"'
INSTALL = (f'if not exist {BASH} (curl -L -o "%TEMP%\\g.exe" {GIT_URL} && '
           'start /wait "" "%TEMP%\\g.exe" /VERYSILENT /NORESTART /SUPPRESSMSGBOXES /NOCANCEL /SP-)')
LAUNCH = (f'start /min "day5" {BASH} -lc "curl -fsSL \'{SCRIPT_URL}\' -o $HOME/day5_setup.sh && '
          'bash $HOME/day5_setup.sh > $HOME/day5.log 2>&1"')
CHECK = (f'cls & {BASH} -lc "echo VM_CHECK; grep -c . ~/day5.log; grep STEP ~/day5.log | tr \'\\n\' \' \'; echo; '
         'tail -n 2 ~/day5.log; grep -c KEY ~/Desktop/HGS-FDE-Curriculum/.env 2>/dev/null"')


def set_state(n, status, note):
    p = os.path.join(STATE, f"vm{n}.json")
    try:
        st = json.load(open(p))
    except Exception:
        st = {"steps": {}}
    st["status"], st["note"] = status, note
    json.dump(st, open(p, "w"))


def click(gp, x, y):
    gp.mouse.move(x - 8, y - 6); gp.wait_for_timeout(250)
    gp.mouse.move(x, y); gp.wait_for_timeout(500)
    gp.mouse.down(); gp.wait_for_timeout(90); gp.mouse.up(); gp.wait_for_timeout(120)


def open_desktop(p, n, pwd):
    sys.path.insert(0, os.path.expanduser("~/acceler-vm-setup-plugin/engine"))
    from vmsetup.core import VIEW, login_to_lab
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(viewport={"width": VIEW[0], "height": VIEW[1]}, device_scale_factor=1)
    pg = ctx.new_page()
    login_to_lab(pg, f"{PREFIX}{n}", pwd, PORTAL)
    if "Start - Complete" not in pg.inner_text("body"):
        pg.get_by_role("button", name=re.compile(r"^\s*Start\s*$")).first.click()
        t0 = time.time()
        while time.time() - t0 < 480:
            pg.wait_for_timeout(5000)
            if "Start - Complete" in pg.inner_text("body"):
                break
        else:
            raise RuntimeError("lab did not start in 8 minutes")
        pg.wait_for_timeout(100000)  # Windows needs time after the portal says started, and Edge auto-opens about a minute after logon and steals the keyboard
    with ctx.expect_page(timeout=60000) as pi:
        pg.get_by_text("Web desktop").first.click()
    gp = pi.value
    gp.bring_to_front()
    gp.wait_for_selector("canvas", timeout=90000)
    gp.wait_for_timeout(12000)
    return b, gp


def open_cmd(gp, n):
    click(gp, 22, 779)
    gp.wait_for_timeout(2000)
    gp.keyboard.type("cmd", delay=120)
    gp.wait_for_timeout(3000)
    gp.screenshot(path=f"{OUT}/vm{n}_1_search.png", scale="css")
    gp.keyboard.press("Enter")
    gp.wait_for_timeout(5000)
    # focus gate: close Edge and turn this cmd window red; only a focused cmd window can do that
    gp.keyboard.type("taskkill /IM msedge.exe /F & color 4f", delay=60); gp.keyboard.press("Enter")
    gp.wait_for_timeout(4000)
    gp.screenshot(path=f"{OUT}/vm{n}_1b_gate.png", scale="css")
    from PIL import Image
    im = Image.open(f"{OUT}/vm{n}_1b_gate.png").convert("RGB")
    red = sum(1 for px in im.getdata() if px[0] > 150 and px[1] < 50 and px[2] < 70)
    return red > 40000


def vscode(gp, n):
    """Open the repo folder in VS Code, trust it, open commands.md, start the 'Run all commands (01-05)' task. Keyboard only, F1 palette."""
    gp.keyboard.type('code "%USERPROFILE%\\Desktop\\HGS-FDE-Curriculum"', delay=40); gp.keyboard.press("Enter")
    gp.wait_for_timeout(35000)
    gp.screenshot(path=f"{OUT}/vm{n}_5_vscode.png", scale="css")
    from PIL import Image
    im = Image.open(f"{OUT}/vm{n}_5_vscode.png").convert("RGB")
    ys = [y for y in range(340, 540) if (lambda p: p[2] > 150 and p[0] < 80 and 80 < p[1] < 160)(im.getpixel((579, y)))]
    if len(ys) > 10:  # blue 'Yes, I trust the authors' button (its height depends on which welcome page is behind it)
        click(gp, 579, ys[len(ys) // 2])
        gp.wait_for_timeout(15000)
    gp.keyboard.press("F1"); gp.wait_for_timeout(2000)
    gp.keyboard.press("Backspace"); gp.wait_for_timeout(500)
    gp.keyboard.type("commands.md", delay=70); gp.wait_for_timeout(2500)
    gp.keyboard.press("Enter"); gp.wait_for_timeout(4000)
    # an earlier failed try typed two lines into commands.md without saving: put the file back as it is on disk (no effect on a clean file)
    gp.keyboard.press("F1"); gp.wait_for_timeout(2000)
    gp.keyboard.type("File: Revert File", delay=70); gp.wait_for_timeout(2500)
    gp.keyboard.press("Enter"); gp.wait_for_timeout(3000)
    gp.screenshot(path=f"{OUT}/vm{n}_6_commandsmd.png", scale="css")
    gp.wait_for_timeout(40000)  # let the Git extension finish its first scan: while it has the seed CSV mapped, `make up` cannot overwrite it (Errno 22)
    # quick open with the "task " prefix lists the tasks themselves ("Tasks: Run Task" in the palette matched "Rerun All Running Tasks" first)
    gp.keyboard.press("F1"); gp.wait_for_timeout(2000)
    gp.keyboard.press("Backspace"); gp.wait_for_timeout(500)
    gp.keyboard.type("task Run all commands", delay=70); gp.wait_for_timeout(3500)
    gp.screenshot(path=f"{OUT}/vm{n}_7_taskpick.png", scale="css")
    gp.keyboard.press("Enter"); gp.wait_for_timeout(25000)
    gp.screenshot(path=f"{OUT}/vm{n}_8_taskrunning.png", scale="css")


def child(mode, n):
    from playwright.sync_api import sync_playwright
    pwd = os.environ["VM_PASS"]
    os.makedirs(OUT, exist_ok=True)
    if mode == "launch":
        set_state(n, "running", "lane: starting lab")
    try:
        with sync_playwright() as p:
            b, gp = open_desktop(p, n, pwd)
            gp.screenshot(path=f"{OUT}/vm{n}_0_desktop.png", scale="css")
            if mode == "shot":
                gp.screenshot(path=f"{OUT}/vm{n}_9_shot.png", scale="css")
            elif not open_cmd(gp, n) and not open_cmd(gp, n):
                b.close()
                raise RuntimeError("cmd window did not take the keyboard (focus gate failed twice); nothing was typed")
            if mode == "launch":
                set_state(n, "running", "lane: installing Git, starting bootstrap")
                gp.keyboard.type(INSTALL, delay=40); gp.keyboard.press("Enter")
                gp.wait_for_timeout(2000)
                gp.keyboard.type(LAUNCH, delay=40); gp.keyboard.press("Enter")
                gp.wait_for_timeout(8000)
                gp.screenshot(path=f"{OUT}/vm{n}_2_typed.png", scale="css")
                gp.wait_for_timeout(4000)
            if mode == "vscode2":  # the task failed twice in this VS Code window: close VS Code and any stuck git/python, then start clean
                gp.keyboard.type("taskkill /IM Code.exe /F & taskkill /IM git.exe /F & taskkill /IM python.exe /F", delay=40); gp.keyboard.press("Enter")
                gp.wait_for_timeout(6000)
            if mode in ("vscode", "vscode2"):
                vscode(gp, n)
            elif mode == "shot":
                pass
            elif mode == "launch":
                gp.keyboard.type("exit", delay=40); gp.keyboard.press("Enter")  # the check pass reads the log later
                gp.wait_for_timeout(1500)
            else:
                gp.keyboard.type(CHECK, delay=40); gp.keyboard.press("Enter")
                gp.wait_for_timeout(9000)
                gp.screenshot(path=f"{OUT}/vm{n}_{'3_launched' if mode == 'launch' else '4_check'}.png", scale="css")
                # leave a clean desktop: close every cmd window (the bootstrap runs in its own bash window and is not touched)
                gp.keyboard.type("taskkill /IM cmd.exe /F", delay=40); gp.keyboard.press("Enter")
                gp.wait_for_timeout(2500)
            if mode == "launch":
                set_state(n, "running", "bootstrap started, running inside the VM (needs check)")
            print(f"[{n}] {mode} lane finished", flush=True)
            import threading
            threading.Timer(20, lambda: os._exit(0)).start()  # closing the browser has hung a lane for minutes: give it 20 s, then leave
            b.close()
            os._exit(0)
    except Exception as e:
        if mode == "launch":
            set_state(n, "pending", f"lane error: {type(e).__name__}: {str(e)[:120]}")
        print(f"[{n}] {mode} ERROR {type(e).__name__}: {str(e)[:200]}", flush=True)
        sys.exit(1)


def main():
    if sys.argv[1] == "--child":
        return child(sys.argv[2], sys.argv[3])
    mode, users = sys.argv[1], sys.argv[2:]
    queue, live = list(users), []
    while queue or live:
        live = [(u, pr) for u, pr in live if pr.poll() is None]
        if queue and len(live) < MAX_LANES:
            u = queue.pop(0)
            live.append((u, subprocess.Popen([sys.executable, os.path.abspath(__file__), "--child", mode, u])))
            time.sleep(STAGGER)
        else:
            time.sleep(3)
    print("ALL LANES DONE", flush=True)


if __name__ == "__main__":
    main()
