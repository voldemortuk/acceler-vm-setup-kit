"""Regression tests for the findings of the 2026-11-19 bug hunt, plus the additive (keep_existing) mode."""
import argparse, contextlib, copy, io, os, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
from helpers import MIN_RECIPE, FakeLabPage, FakeVM, cleanup, fake_session, make_job  # noqa: E402
from test_offline import vm_for  # noqa: E402
from vmsetup import cli, core, flow, lanes, recipe as rcp  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


class TestSecrets(unittest.TestCase):
    def test_redact_replaces_registered_secret_everywhere(self):
        core.register_secret("S3cr3t!pw-XYZ")
        self.assertNotIn("S3cr3t!pw-XYZ", core.redact('Call log: - fill("S3cr3t!pw-XYZ") - retry fill("S3cr3t!pw-XYZ")'))

    def test_log_output_is_redacted(self):
        core.register_secret("S3cr3t!pw-XYZ")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            core.log("login with", "S3cr3t!pw-XYZ")
        self.assertNotIn("S3cr3t!pw-XYZ", buf.getvalue())

    def test_run_vm_stores_redacted_exception_text(self):
        job = make_job()
        o = flow.lab_session

        def boom(*a, **k):
            core.register_secret("S3cr3t!pw-XYZ")
            raise RuntimeError('Page.fill: Timeout - fill("S3cr3t!pw-XYZ")')

        flow.lab_session = boom
        try:
            rec = flow.run_vm(None, "02", "S3cr3t!pw-XYZ", MIN_RECIPE, job)
        finally:
            flow.lab_session = o
            cleanup(job)
        self.assertNotIn("S3cr3t!pw-XYZ", str(rec))
        self.assertTrue(rec["flags"])


class TestStartLab(unittest.TestCase):
    def test_portal_notice_is_named(self):
        page = FakeLabPage("Latest Status Stop - Complete\nLab not started. Please retry.", start_buttons=0)
        with self.assertRaises(core.Abort) as cm:
            core.start_lab(page, {"steps": []})
        self.assertIn("Lab not started", str(cm.exception))


class TestStateVersusScreen(unittest.TestCase):
    def setUp(self):
        r = copy.deepcopy(MIN_RECIPE)
        r["desktop"] = {"states": [], "final": {"ref": "taskbar", "edge_icon": [37, 240]}}
        self.recipe = r
        self.job = make_job(r)
        self.orig = flow.lab_session
        self.vm = FakeVM(state="original")
        flow.lab_session = lambda *a, **k: fake_session(self.vm)

    def tearDown(self):
        flow.lab_session = self.orig
        cleanup(self.job)

    def test_desktop_is_rechecked_when_the_progress_file_says_done(self):
        core.save_state("16", {"edge_done": True, "desktop_done": True, "edge_fp": flow.recipe_fingerprint(self.recipe)})
        flow.run_vm(None, "16", "pw", self.recipe, self.job)
        self.assertGreater(self.vm.screen_checks, 0)

    def test_edited_recipe_resets_edge_progress(self):
        core.save_state("16", {"edge_done": True, "edge_fp": flow.recipe_fingerprint(self.recipe)})
        self.recipe["edge"]["shortcuts"].append({"name": "B", "url": "https://b.test"})
        calls = []
        o = flow.edge_phase
        flow.edge_phase = lambda *a, **k: calls.append(1)
        try:
            flow.run_vm(None, "16", "pw", self.recipe, self.job)
        finally:
            flow.edge_phase = o
        self.assertTrue(calls)

    def test_same_recipe_keeps_edge_progress(self):
        core.save_state("16", {"edge_done": True, "edge_fp": flow.recipe_fingerprint(self.recipe)})
        calls = []
        o = flow.edge_phase
        flow.edge_phase = lambda *a, **k: calls.append(1)
        try:
            flow.run_vm(None, "16", "pw", self.recipe, self.job)
        finally:
            flow.edge_phase = o
        self.assertFalse(calls)

    def test_unmanaged_desktop_is_not_touched(self):
        self.recipe["desktop"]["enforce"] = False
        vm = FakeVM(state="original")
        flow.lab_session = lambda *a, **k: fake_session(vm)
        o = flow.edge_phase
        flow.edge_phase = lambda *a, **k: None  # the Edge phase itself looks at the desktop to find the Edge icon
        try:
            flow.run_vm(None, "16", "pw", self.recipe, self.job)
        finally:
            flow.edge_phase = o
        self.assertEqual((vm.screen_checks, vm.clicks, vm.presses), (0, [], []))


class TestValidation(unittest.TestCase):
    def _errs(self, recipe, extra_files=None):
        job = make_job(recipe)
        try:
            for rel, text in (extra_files or {}).items():
                os.makedirs(os.path.dirname(os.path.join(job, rel)), exist_ok=True)
                with open(os.path.join(job, rel), "w") as fh:
                    fh.write(text)
            return rcp.validate(job, rcp.load(job), need_password=False)
        finally:
            cleanup(job)

    def _desktop(self, delete=None, close=True, arrange=None, enforce=True):
        r = copy.deepcopy(MIN_RECIPE)
        r["edge"]["close_when_done"] = close
        r["desktop"] = {"enforce": enforce, "states": [{"name": "o", "ref": "taskbar", "edge_icon": [37, 552], "delete": delete or [[1, 2]]}],
                        "final": {"ref": "taskbar", "edge_icon": [37, 240]}, "arrange": arrange or []}
        return r

    def test_malformed_points_are_rejected(self):
        self.assertTrue(any("delete" in e for e in self._errs(self._desktop(delete=[[37, 135], [37]]))))
        self.assertTrue(any("arrange" in e for e in self._errs(self._desktop(arrange=[[[1, 2], [3]]]))))
        r = self._desktop()
        r["desktop"]["final"]["edge_icon"] = "37,240"
        self.assertTrue(any("edge_icon" in e for e in self._errs(r)))

    def test_valid_desktop_passes(self):
        self.assertEqual(self._errs(self._desktop(arrange=[[[37, 448], [37, 135]]])), [])

    def test_open_edge_with_managed_desktop_is_rejected(self):
        self.assertTrue(any("close_when_done" in e for e in self._errs(self._desktop(close=False))))
        self.assertEqual(self._errs(self._desktop(close=False, enforce=False)), [])

    def test_check_does_not_execute_custom_code(self):
        r = copy.deepcopy(MIN_RECIPE)
        r["edge"]["shortcuts"] = [{"name": "A", "url_from": "current_tab", "prepare": "x"}]
        r["custom_steps"] = {"x": {"file": "custom/x.py"}}
        marker = os.path.join(tempfile.gettempdir(), "vmsetup_ran_on_check")
        if os.path.exists(marker):
            os.remove(marker)
        errs = self._errs(r, {"custom/x.py": f"open({marker!r}, 'w').write('x')\ndef run(ctx):\n    pass\n"})
        self.assertEqual(errs, [])
        self.assertFalse(os.path.exists(marker))

    def test_custom_step_without_run_or_with_syntax_error_is_reported(self):
        r = copy.deepcopy(MIN_RECIPE)
        r["edge"]["shortcuts"] = [{"name": "A", "url_from": "current_tab", "prepare": "x"}]
        r["custom_steps"] = {"x": {"file": "custom/x.py"}}
        self.assertTrue(any("run" in e for e in self._errs(r, {"custom/x.py": "def other():\n    pass\n"})))
        self.assertTrue(any("syntax" in e for e in self._errs(r, {"custom/x.py": "def run(:\n"})))

    def test_keep_existing_counts_towards_the_tile_limit(self):
        r = copy.deepcopy(MIN_RECIPE)
        r["edge"]["keep_existing"] = 6
        self.assertTrue(any("more than 6" in e for e in self._errs(r)))
        r["edge"]["keep_existing"] = -1
        self.assertTrue(any("existing_shortcuts" in e for e in self._errs(r)))


class TestCli(unittest.TestCase):
    def test_status_shows_the_newest_run(self):
        job = make_job()
        try:
            for name, t in (("audit-20261118-090000", 1000), ("20261119-101500", 2000)):
                os.makedirs(os.path.join(job, "runs", name))
                p = os.path.join(job, "runs", name, "results.jsonl")
                with open(p, "w") as fh:
                    fh.write('{"n": "04", "flags": [], "accept": {"x": true}}\n')
                os.utime(p, (t, t))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cli.cmd_status(argparse.Namespace(job=job, run_id=None))
            self.assertIn("run 20261119-101500", buf.getvalue())
        finally:
            cleanup(job)

    def test_status_without_runs_is_a_clean_error(self):
        job = make_job()
        try:
            with self.assertRaises(SystemExit):
                cli.cmd_status(argparse.Namespace(job=job, run_id=None))
        finally:
            cleanup(job)

    def test_sweep_runs_when_the_parent_is_interrupted(self):
        job = make_job()
        os.environ["VM_PASS"] = "pw"
        swept = []
        o_children, o_sweep = lanes.run_children, cli._sweep
        cli.lanes.run_children = lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt())
        cli._sweep = lambda *a, **k: swept.append(a)
        try:
            ns = argparse.Namespace(job=job, users=["04", "05"], lanes=2, run_id="r1", dry_run=False, no_sweep=False, child=False, headed=False, learn=False)
            with self.assertRaises(KeyboardInterrupt):
                cli.cmd_run(ns)
            self.assertTrue(swept)
        finally:
            cli.lanes.run_children, cli._sweep = o_children, o_sweep
            cleanup(job)


class TestRepoHygiene(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, ".git")), "not inside the git checkout")
    def test_build_output_is_ignored(self):
        for path in ("engine/build/lib/vmsetup/core.py", "engine/vmsetup.egg-info/PKG-INFO"):
            self.assertEqual(subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", path]).returncode, 0, path)


if __name__ == "__main__":
    unittest.main()


class TestLearnMode(unittest.TestCase):
    def test_gate_learns_a_missing_reference_then_enforces_it(self):
        from PIL import Image, ImageDraw
        from test_offline import FakePage
        job = make_job()
        try:
            im = Image.new("RGB", (1360, 800), (255, 255, 255))
            ImageDraw.Draw(im).rectangle([100, 100, 160, 130], fill=(10, 10, 10))
            vm = core.VM(FakePage(im), job, {"n": "t", "checks": {}}, job)
            self.assertFalse(core.ref_exists("my_ref"))
            core.LEARN["on"] = True
            self.assertTrue(vm.gate("g", (90, 90, 200, 140), "my_ref", thr=5, timeout=0))
            core.LEARN["on"] = False
            self.assertTrue(core.ref_exists("my_ref"))
            self.assertTrue(vm.gate("g2", (90, 90, 200, 140), "my_ref", thr=5, timeout=0, soft=True))
            other = core.VM(FakePage(Image.new("RGB", (1360, 800), (255, 255, 255))), job, {"n": "t", "checks": {}}, job)
            self.assertFalse(other.gate("g3", (90, 90, 200, 140), "my_ref", thr=5, timeout=0, soft=True))
        finally:
            core.LEARN["on"] = False
            cleanup(job)

    def test_without_learn_a_missing_reference_is_an_error(self):
        from test_offline import FakePage
        from PIL import Image
        job = make_job()
        try:
            vm = core.VM(FakePage(Image.new("RGB", (1360, 800), (255, 255, 255))), job, {"n": "t", "checks": {}}, job)
            with self.assertRaises(FileNotFoundError):
                vm.gate("g", (0, 0, 10, 10), "nope", thr=5, timeout=0)
        finally:
            cleanup(job)


class TestAdditiveAndTaskbar(unittest.TestCase):
    def _errs(self, edge_extra, taskbar=None):
        r = copy.deepcopy(MIN_RECIPE)
        r["edge"].update(edge_extra)
        if taskbar is not None:
            r["taskbar"] = taskbar
        job = make_job(r)
        try:
            return rcp.validate(job, rcp.load(job), need_password=False)
        finally:
            cleanup(job)

    def test_edge_counts(self):
        self.assertEqual(flow.edge_counts({}), (None, [], 0))
        self.assertEqual(flow.edge_counts({"existing_shortcuts": 2}), (2, [], 2))
        self.assertEqual(flow.edge_counts({"existing_shortcuts": 2, "remove_existing": [1]}), (2, [(1, None)], 1))
        self.assertEqual(flow.edge_counts({"existing_shortcuts": 3, "remove_existing": [{"index": 1, "icon_ref": "tile_icon_colab"}]}), (3, [(1, "tile_icon_colab")], 2))
        self.assertEqual(flow.edge_counts({"keep_existing": 2})[2], 2)

    def test_remove_existing_is_validated(self):
        self.assertEqual(self._errs({"existing_shortcuts": 2, "remove_existing": [1]}), [])
        self.assertEqual(self._errs({"existing_shortcuts": 2, "remove_existing": [{"index": 1, "icon_ref": "tile_icon_colab"}]}), [])
        self.assertTrue(any("remove_existing" in e for e in self._errs({"existing_shortcuts": 2, "remove_existing": [2]})))
        self.assertTrue(any("remove_existing" in e for e in self._errs({"remove_existing": [0]})))
        self.assertTrue(any("twice" in e for e in self._errs({"existing_shortcuts": 2, "remove_existing": [1, 1]})))
        self.assertTrue(any("icon_ref" in e for e in self._errs({"existing_shortcuts": 2, "remove_existing": [{"index": 1, "icon_ref": "nope"}]})))
        self.assertTrue(any("not both" in e for e in self._errs({"existing_shortcuts": 1, "keep_existing": 1})))

    def test_taskbar_section_is_validated(self):
        self.assertEqual(self._errs({}, taskbar=True), [])
        self.assertTrue(any("taskbar" in e for e in self._errs({}, taskbar="yes")))

    def test_taskbar_state_is_read_from_the_icons(self):
        for ref, edge_open, want in (("taskbar_chrome_edge_open", True, "before"), ("taskbar_edge_only_open", True, "after"),
                                     ("taskbar_chrome_only_closed", False, "before"), ("taskbar_edge_only_closed", False, "after")):
            vm = vm_for(core.refimg(ref))
            self.assertEqual(vm.taskbar_state(edge_open), want, ref)
        self.assertEqual(vm_for(__import__("PIL.Image", fromlist=["Image"]).new("RGB", (1360, 800), (0, 0, 0))).taskbar_state(True), "unknown")

    def test_omnibox_focus_is_detected_by_the_blue_ring(self):
        from PIL import Image, ImageDraw
        plain = Image.new("RGB", (1360, 800), (255, 255, 255))
        self.assertFalse(vm_for(plain).omnibox_focused())
        ringed = plain.copy()
        ImageDraw.Draw(ringed).rectangle([80, 45, 1170, 47], fill=(0, 95, 184))
        self.assertTrue(vm_for(ringed).omnibox_focused())

    def test_typing_is_refused_when_the_address_bar_never_takes_focus(self):
        from PIL import Image
        vm = vm_for(Image.new("RGB", (1360, 800), (255, 255, 255)))
        typed = []
        vm.type = lambda t: typed.append(t)
        vm.press = lambda *a, **k: None
        vm.click = lambda *a, **k: None
        with self.assertRaises(core.Abort):
            vm.goto("edge://newtab")
        self.assertEqual(typed, [])


class TestTileIcon(unittest.TestCase):
    def _vm_with_tile(self, name, grey=False):
        from PIL import ImageOps
        from test_offline import new_tab_page
        im = new_tab_page(3)  # folder tile at 595, second tile at 680, Add at 765
        icon = core.refimg(name).crop(core.B_TILE_ICON)
        if grey:
            icon = ImageOps.grayscale(icon).convert("RGB")
        im.paste(icon, (662, 276))  # second tile position: x 680 -> 662..698
        return vm_for(im)

    def test_colour_icon_matches_its_own_reference_only(self):
        vm = self._vm_with_tile("tile_icon_colab")
        self.assertTrue(vm.tile_is(1, "tile_icon_colab"))
        self.assertFalse(vm.tile_is(1, "tile_icon_drive"))

    def test_grey_loading_icon_is_still_recognised_by_closest_match(self):
        vm = self._vm_with_tile("tile_icon_colab", grey=True)
        self.assertTrue(vm.tile_is(1, "tile_icon_colab"))
        self.assertFalse(vm.tile_is(1, "tile_icon_drive"))

    def test_screenshot_timeouts_are_retried(self):
        calls = []

        class Flaky:
            def screenshot(self, path=None):
                calls.append(1)
                if len(calls) < 3:
                    raise TimeoutError("Page.screenshot: Timeout 30000ms exceeded")
                from PIL import Image
                import io
                b = io.BytesIO()
                Image.new("RGB", (1360, 800), (1, 2, 3)).save(b, "PNG")
                return b.getvalue()

            def wait_for_timeout(self, ms):
                pass

        vm = core.VM(Flaky(), tempfile.gettempdir(), {"n": "t", "checks": {}}, tempfile.gettempdir())
        self.assertEqual(vm.img().getpixel((5, 5)), (1, 2, 3))
        self.assertEqual(len(calls), 3)


class TestZoomIcon(unittest.TestCase):
    def test_magnifier_is_found_at_either_position(self):
        from PIL import Image, ImageDraw
        blank = Image.new("RGB", (1360, 800), (255, 255, 255))
        self.assertFalse(vm_for(blank).zoom_icon())
        for x in (1100, 1128):
            im = blank.copy()
            ImageDraw.Draw(im).ellipse([x - 8, 52, x + 8, 68], outline=(60, 60, 60), width=3)
            self.assertTrue(vm_for(im).zoom_icon(), x)


class TestTaskbarReading(unittest.TestCase):
    def test_vm10_style_highlight_does_not_matter(self):
        from PIL import ImageDraw
        im = core.refimg("taskbar_edge_only_open").copy()
        ImageDraw.Draw(im).rectangle([204, 764, 238, 770], fill=(200, 200, 200))  # a lighter button background above the icon
        self.assertEqual(vm_for(im).taskbar_state(), "after")

    def test_empty_slot_is_unknown(self):
        from PIL import Image
        self.assertEqual(vm_for(Image.new("RGB", (1360, 800), (0, 0, 0))).taskbar_state(), "unknown")


class TestSlowDesktop(unittest.TestCase):
    def test_a_desktop_that_is_still_loading_is_waited_for(self):
        seen = iter(["unknown", "unknown", "final"])
        calls = []

        class V:
            rec = {"steps": [], "flags": []}

            def desk_state(self, d):
                s = next(seen)
                calls.append(s)
                return s

            def taskbar_ready(self): return True
            def dbl(self, *a): self.opened = True
            def edge_visible(self): return getattr(self, "opened", False)
            def d(self, *a, **k): return 99
            def wait(self, ms): pass
            def shot(self, n): return n

        v = V()
        core.open_edge_from_desktop(v, {"final": {"ref": "x", "edge_icon": [37, 240]}, "states": []}, v.rec)
        self.assertEqual(calls, ["unknown", "unknown", "final"])


class TestRetry(unittest.TestCase):
    def test_transient_failures_are_retryable_and_real_ones_are_not(self):
        self.assertTrue(cli._retryable({"flags": ["Edge did not open"]}))
        self.assertTrue(cli._retryable({"flags": ["exception: TimeoutError: Page.goto: Timeout 60000ms exceeded."]}))
        self.assertFalse(cli._retryable({"flags": ["tile 2 is not the shortcut meant for removal (its icon differs): nothing more was removed"]}))
        self.assertFalse(cli._retryable({"flags": ["the lab page has 0 Start button(s), expected 1 (status 'Stop - Complete'); the portal says: 'Duration Quota'"]}))
        self.assertFalse(cli._retryable({"flags": []}))
