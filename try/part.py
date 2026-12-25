"""One part of the complete test suite; what fails becomes a note. part.py <number> <of how many>"""
import re
import subprocess
import sys
from pathlib import Path

n, of = int(sys.argv[1]), int(sys.argv[2])
mods = [f"tests.{p.stem}" for i, p in enumerate(sorted(Path("tests").glob("test_*.py"))) if i % of == n]
r = subprocess.run([sys.executable, "-m", "unittest", *mods], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
print(r.stdout[-20000:])
esc = lambda s: s.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
end = re.findall(r"^(?:Ran .*|OK.*|FAILED.*)$", r.stdout, re.M)[-2:]
print(f"::notice title=Part {n} on {sys.platform}::{' '.join(end)}")
for m in list(re.finditer(r"^(?:FAIL|ERROR): .*?(?=^={20}|\Z)", r.stdout, re.M | re.S))[:9]:
    print(f"::error title=Part {n} on {sys.platform}::{esc(m[0][:300] + ' … ' + m[0][-900:])}")
sys.exit(r.returncode)
