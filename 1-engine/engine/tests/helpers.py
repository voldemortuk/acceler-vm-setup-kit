import contextlib, json, os, shutil, tempfile, time

from vmsetup import core

MIN_RECIPE = {
    "name": "t",
    "portal": {"login_url": "https://x.test/home", "user_prefix": "u", "password_env": "VM_PASS"},
    "edge": {"shortcuts": [{"name": "A", "url": "https://a.test"}], "empty_favorites": True, "close_when_done": True},
}


def make_job(recipe=None):
    d = tempfile.mkdtemp(prefix="vmsetup_test_")
    with open(os.path.join(d, "recipe.json"), "w") as fh:
        json.dump(recipe or MIN_RECIPE, fh)
    core.configure(d)
    return d


def cleanup(d):
    shutil.rmtree(d, ignore_errors=True)


class FakeVM:
    """Stands in for core.VM: records what the flow asks of the screen and touches nothing."""

    def __init__(self, state="final", edge_open=False):
        self.rec = {"n": "16", "checks": {}, "flags": [], "steps": [], "accept": {}}
        self.t_session = time.time() - 1000
        self.state, self.edge_open = state, edge_open
        self.screen_checks = 0
        self.clicks, self.presses, self.close_calls = [], [], 0
        self.run_dir = tempfile.gettempdir()

    def desk_state(self, desktop):
        self.screen_checks += 1
        return self.state

    def edge_visible(self):
        return self.edge_open

    def close_edge(self):
        self.close_calls += 1
        self.edge_open = False

    def click(self, x, y, *a, **k):
        self.clicks.append((x, y))

    def press(self, key, times=1):
        self.presses.append(key)

    def wait(self, ms): pass
    def move(self, x, y): pass
    def shot(self, name): return name
    def drag(self, *a): pass
    def gate(self, *a, **k): return True


@contextlib.contextmanager
def fake_session(vm):
    yield vm, None


class FakeLabPage:
    """Enough of a Playwright page for core.start_lab."""

    def __init__(self, body, start_buttons=0):
        self.body, self.start_buttons = body, start_buttons

    def inner_text(self, sel):
        return self.body

    def get_by_role(self, role, name=None):
        n = self.start_buttons

        class _L:
            def count(self_inner):
                return n

        return _L()
