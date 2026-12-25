"""BUCS's own functions, called from a background program without a window, like the BUCS server."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import browser, win_actions

for line in sys.stdin:
    m = json.loads(line)
    t0 = time.perf_counter()
    try:
        r = {"app": lambda: win_actions.open_app(m["arg"]), "folder": lambda: win_actions.open_folder(m["arg"]),
             "page": lambda: browser.open_url(m["arg"]), "tab": lambda: browser.open_url(m["arg"], False, False)}[m["op"]]()
    except Exception as e:
        r = {"ok": False, "say": f"{type(e).__name__}: {e}"}
    r["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    print(json.dumps(r, default=str), flush=True)
