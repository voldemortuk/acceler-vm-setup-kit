"""Offline tests: no lab, no browser, no client material. Synthetic images and the engine's generic references only."""
import io, json, os, shutil, tempfile, unittest

from PIL import Image, ImageDraw

from vmsetup import core, lanes, recipe as rcp

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "recipe.example.json")


def new_tab_page(n_tiles):
    """Synthetic New tab page: wallpaper plus n white tiles, the last one the dark-plus 'Add shortcut' tile."""
    im = Image.new("RGB", (1360, 800), (80, 100, 90))
    d = ImageDraw.Draw(im)
    for k in range(n_tiles):
        cx = core.tile_x(n_tiles, k)
        d.rectangle([cx - 18, 276, cx + 18, 311], fill=(255, 255, 255))
        if k == n_tiles - 1:
            d.rectangle([cx - 7, 292, cx + 7, 294], fill=(20, 20, 20))
            d.rectangle([cx - 1, 286, cx + 1, 300], fill=(20, 20, 20))
        else:
            d.ellipse([cx - 8, 285, cx + 8, 301], fill=(200, 60, 60))
    return im


class FakePage:
    def __init__(self, im):
        b = io.BytesIO()
        im.save(b, "PNG")
        self.data = b.getvalue()

    def screenshot(self, path=None):
        return self.data

    def wait_for_timeout(self, ms):
        pass


def vm_for(im):
    return core.VM(FakePage(im), tempfile.gettempdir(), {"n": "t", "checks": {}}, tempfile.gettempdir())


class TestCore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        core.configure(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_count_tiles(self):
        for n in (1, 2, 3, 4, 5):
            self.assertEqual(core.count_tiles(new_tab_page(n)), n, f"{n} tiles")

    def test_tile_x_is_centered_and_spaced(self):
        self.assertEqual(core.tile_x(1, 0), 680)
        self.assertEqual(core.tile_x(3, 1), 680)
        self.assertEqual(core.tile_x(3, 2) - core.tile_x(3, 0), 170)

    def test_masked_copy_keeps_only_the_region(self):
        im = Image.new("RGB", (1360, 800), (200, 10, 10))
        out = core.masked_copy(im, [(100, 100, 200, 150)])
        self.assertEqual(out.getpixel((150, 120)), (200, 10, 10))
        self.assertEqual(out.getpixel((50, 50)), (0, 0, 0))
        self.assertEqual(out.getpixel((300, 300)), (0, 0, 0))

    def test_masked_copy_scales_with_a_2x_screenshot(self):
        im = Image.new("RGB", (2720, 1600), (9, 9, 9))
        out = core.masked_copy(im, [(100, 100, 200, 150)])
        self.assertEqual(out.getpixel((300, 250)), (9, 9, 9))
        self.assertEqual(out.getpixel((10, 10)), (0, 0, 0))

    def test_generic_refs_exist_and_are_self_consistent(self):
        for name in ("edge_ntp", "dialog", "leave_dialog", "restore_bubble", "edge_windowed", "taskbar"):
            self.assertTrue(core.ref_exists(name), name)
        ref = core.refimg("edge_ntp")
        v = vm_for(ref)
        self.assertTrue(v.edge_visible())
        self.assertTrue(v.single_tab())
        self.assertTrue(v.fav_empty())

    def test_checks_fail_on_a_blank_screen(self):
        v = vm_for(Image.new("RGB", (1360, 800), (30, 30, 30)))
        self.assertFalse(v.edge_visible())
        self.assertFalse(v.single_tab())
        self.assertFalse(v.fav_empty())

    def test_gate_soft_fail_returns_false_without_abort_file(self):
        v = vm_for(Image.new("RGB", (1360, 800), (30, 30, 30)))
        self.assertFalse(v.gate("x", core.B_FAV, "edge_ntp", thr=5, timeout=0, soft=True))
        self.assertFalse(os.path.exists(os.path.join(tempfile.gettempdir(), "ABORT_never")))

    def test_three_failures_of_one_gate_write_abort(self):
        d = tempfile.mkdtemp()
        try:
            for _ in range(3):
                core.note_gate_fail(d, "g")
            self.assertTrue(core.aborted(d))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestLanes(unittest.TestCase):
    def test_split_round_robin_and_cap(self):
        self.assertEqual(lanes.split(list("abcdef"), 3), [["a", "d"], ["b", "e"], ["c", "f"]])
        self.assertEqual(len(lanes.split([str(i) for i in range(30)], 20)), lanes.MAX_LANES)
        self.assertEqual(lanes.split(["a"], 6), [["a"]])

    def test_is_ok_for_each_record_kind(self):
        self.assertTrue(lanes.is_ok({"clean": True}))
        self.assertFalse(lanes.is_ok({"clean": False}))
        self.assertTrue(lanes.is_ok({"after": "Stop - Complete", "flags": []}))
        self.assertFalse(lanes.is_ok({"after": "Start - Complete", "flags": []}))
        self.assertTrue(lanes.is_ok({"flags": [], "accept": {"a": True}}))
        self.assertFalse(lanes.is_ok({"flags": [], "accept": {"a": False}}))


class TestRecipe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        core.configure(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_example_recipe_loads_and_placeholders_are_flagged(self):
        shutil.copy(EXAMPLE, os.path.join(self.tmp, "recipe.json"))
        r = rcp.load(self.tmp)
        errs = rcp.validate(self.tmp, r, need_password=False)
        self.assertTrue(any("placeholder" in e for e in errs), errs)
        self.assertTrue(any("make_copy" in e for e in errs), "missing custom step file must be reported")
        self.assertTrue(any("desktop_final" in e for e in errs), "missing desktop reference must be reported")
        self.assertTrue(rcp.plan(r, ["04", "05"]))

    def test_valid_minimal_recipe_has_no_problems(self):
        r = {"name": "t", "portal": {"login_url": "https://x.test/home", "user_prefix": "u"},
             "edge": {"shortcuts": [{"name": "A", "url": "https://a.test"}]}}
        with open(os.path.join(self.tmp, "recipe.json"), "w") as fh:
            json.dump(r, fh)
        loaded = rcp.load(self.tmp)
        self.assertEqual(rcp.validate(self.tmp, loaded, need_password=False), [])

    def test_bad_shortcuts_are_reported(self):
        r = {"name": "t", "portal": {"login_url": "https://x.test/home", "user_prefix": "u"},
             "edge": {"shortcuts": [{"name": "A", "url": "ftp://a"}, {"name": "A", "url": "https://b.test"},
                                    {"name": "B", "url_from": "current_tab"}]}}
        with open(os.path.join(self.tmp, "recipe.json"), "w") as fh:
            json.dump(r, fh)
        errs = rcp.validate(self.tmp, rcp.load(self.tmp), need_password=False)
        self.assertTrue(any("http" in e for e in errs))
        self.assertTrue(any("duplicate" in e for e in errs))
        self.assertTrue(any("prepare" in e for e in errs))

    def test_password_is_never_part_of_the_recipe_schema(self):
        shutil.copy(EXAMPLE, os.path.join(self.tmp, "recipe.json"))
        with open(os.path.join(self.tmp, "recipe.json")) as fh:
            text = fh.read().lower()
        self.assertNotIn("password\":", text.replace(" ", "").replace("password_env", ""))


if __name__ == "__main__":
    unittest.main()
