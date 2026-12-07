"""Update the live ticker. usage: python mark.py STEP STATUS NN [NN ...] [--note "text"]
STEP is one of the keys in STEPS below; STATUS is todo | doing | done | blocked."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = [("lab", "Lab open"), ("desktop", "Desktop cleaned"), ("script", "Script downloaded and verified"),
         ("setup", "Day 1 setup complete"), ("taskbar", "Taskbar: Edge pinned, Chrome off"), ("tiles", "Six Edge bookmarks"),
         ("google", "Google ID signed in"), ("checked", "Bookmarks opened and checked"), ("langsmith", "LangSmith signed in"),
         ("cc", "Claude Code installed"), ("claude", "Claude signed in (claude.ai + Claude Code)")]
def load(n):
    p = os.path.join(HERE, "state", f"vm{n}.json")
    return json.load(open(p)) if os.path.exists(p) else {"steps": {k: "todo" for k, _ in STEPS}, "notes": {}}
if __name__ == "__main__":
    a = sys.argv[1:]; note = None
    if "--note" in a: i = a.index("--note"); note = a[i + 1]; a = a[:i]
    for n in a[2:]:
        s = load(n); s["steps"][a[0]] = a[1]; s["t"] = time.strftime("%H:%M")
        if note is not None: s["notes"][a[0]] = note
        os.makedirs(os.path.join(HERE, "state"), exist_ok=True); json.dump(s, open(os.path.join(HERE, "state", f"vm{n}.json"), "w"))
