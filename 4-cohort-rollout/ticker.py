"""Live ticker for a VM rollout: http://127.0.0.1:8802  (reads state/vmNN.json, refreshes every 5 s).
VM_COUNT (default 17) sets how many VMs are shown, TICKER_TITLE the heading. Steps come from mark.py."""
import html, http.server, json, os
from mark import STEPS, load
ICON = {"todo": ("·", "#9aa4b5"), "doing": ("●", "#b26a00"), "done": ("✓", "#0a7a3d"), "blocked": ("!", "#b3261e")}
WORD = {"todo": "to do", "doing": "in progress", "done": "done", "blocked": "needs you"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        vms = [f"{i:02d}" for i in range(1, int(os.environ.get("VM_COUNT", "17")) + 1)]
        tot = done = 0; cards = ""
        for n in vms:
            s = load(n); rows = ""; d = 0
            for k, label in STEPS:
                st = s["steps"].get(k, "todo"); ic, col = ICON[st]; tot += 1
                if st == "done": done += 1; d += 1
                note = s["notes"].get(k, "")
                rows += (f'<li><span class="ic" style="color:{col}" aria-hidden="true">{ic}</span><span class="lb">{html.escape(label)}'
                         f'<span class="sr"> ({WORD[st]})</span></span>' + (f'<span class="nt">{html.escape(note)}</span>' if note else "") + "</li>")
            cards += f'<section><h2>VM {n} <small>{d}/{len(STEPS)}{" · " + s["t"] if "t" in s else ""}</small></h2><ul>{rows}</ul></section>'
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>VM setup</title><style>
body{{font:14px/1.45 -apple-system,Segoe UI,sans-serif;margin:0;background:#f4f6fa;color:#14213d}}
header{{background:#062F7E;color:#fff;padding:16px 24px}}h1{{margin:0;font-size:20px}}header p{{margin:4px 0 0;color:#d6e3ff}}
.bar{{height:8px;background:#27478f;border-radius:4px;margin-top:10px}}.bar i{{display:block;height:8px;border-radius:4px;background:#00D2EE;width:{100*done//max(tot,1)}%}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px;padding:16px 24px}}
section{{background:#fff;border:1px solid #d9dfeb;border-radius:8px;padding:12px 14px}}h2{{margin:0 0 6px;font-size:15px}}h2 small{{font-weight:400;color:#56617a}}
ul{{list-style:none;margin:0;padding:0}}li{{display:grid;grid-template-columns:18px 1fr;column-gap:6px;padding:2px 0}}
.ic{{font-weight:700;text-align:center}}.nt{{grid-column:2;color:#56617a;font-size:12.5px}}.sr{{color:#56617a;font-size:12px}}
.key{{padding:0 24px 20px;color:#56617a}}</style></head><body>
<header><h1>{html.escape(os.environ.get("TICKER_TITLE", "VM setup"))}</h1><p>{done} of {tot} steps done across {len(vms)} VMs. Page refreshes every 5 seconds.</p><div class="bar"><i></i></div></header>
<main>{cards}</main><p class="key">✓ done · ● in progress · ! needs you · · to do</p></body></html>"""
        b = page.encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
os.chdir(os.path.dirname(os.path.abspath(__file__)))
http.server.ThreadingHTTPServer(("127.0.0.1", 8802), H).serve_forever()
