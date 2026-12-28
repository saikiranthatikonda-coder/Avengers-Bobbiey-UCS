"""Which small free model understands spoken orders, and how fast? Real answers of real models on this machine.

Run by .github/workflows/models.yml:  python tools/order_models.py qwen2.5:1.5b granite4.2:3b
It needs a running Ollama, downloads each model and REMOVES it again: not for a PC on which you use these models."""
import asyncio, json, os, platform, statistics as st, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import orders
S = json.load(open("tests/fixtures/order_sentences.json", encoding="utf-8")); B = "http://127.0.0.1:11434"
async def study(m):
    p = subprocess.run(["ollama", "pull", m], capture_output=True, text=True)
    if p.returncode: return f"{m}: could not be loaded: {p.stderr.strip()[-90:]}"
    try:
        t = time.perf_counter(); await orders.choose(B, m, "hello there", 120); cold = time.perf_counter() - t
        good, false, ms, bad = 0, 0, [], []
        for s in S:
            d, x = await orders.choose(B, m, s["say"], 60); ms.append(x)
            ok = d.get("order") == s["order"] and (s["section"] is None or d.get("section") == s["section"]); good += ok
            false += s["order"] == "none" and d.get("order") != "none"
            if not ok: bad.append(f"{s['say']}→{d.get('order')}/{d.get('section')}")
        return f"{m}: {good} of {len(S)} right, {false} of 10 non-orders taken for an order; middle {st.median(ms):.0f} ms, slowest {max(ms):.0f} ms, first load {cold:.1f} s; wrong: " + "; ".join(bad)[:600]
    except Exception as e: return f"{m}: {type(e).__name__} {str(e)[:120]}"
    finally: subprocess.run(["ollama", "rm", m], capture_output=True)
if not os.getenv("CI"): sys.exit("This removes the models it measured. Run it on a test machine (CI=1), not on your own PC.")
rows = [asyncio.run(study(m)) for m in sys.argv[1:]]
print("\n".join(rows)); print(f"::notice title=Spoken orders · {platform.processor() or platform.machine()} {os.cpu_count()} cores::" + "%0A".join(rows))
