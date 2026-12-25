"""Which priority do programs have here, and does a background job of BUCS get a lower one?"""
import os, platform, subprocess, sys
sys.path.insert(0, os.getcwd())
import psutil
import evolution_sandbox as sbx
me = psutil.Process(); up = []
for p in [me, *me.parents()]:
    try: up.append((p.name()[:18], p.nice()))
    except Exception as e: up.append(("?", type(e).__name__))
child = "import os, subprocess, sys; print(os.nice(0), flush=True); subprocess.run([sys.executable, '-c', 'import os; print(os.nice(0))'])"
plain = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True).stdout.split()
p = sbx.background([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True); low = p.communicate(timeout=60)[0].split()
print(f"::notice title=Priorities on {platform.system()} {platform.release()} {platform.machine()}::own {me.nice()}, started normally {plain}, in the background {low}%0Aparents: {up}")
r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_v102_programs.SelfTest"], capture_output=True, text=True, timeout=400)
tail = r.stderr.strip().replace("%", "%25").replace("\n", "%0A")[-1500:]
print(f"::{'notice' if r.returncode == 0 else 'error'} title=SelfTest on {platform.system()} {platform.machine()}::{tail}")
sys.exit(r.returncode)
