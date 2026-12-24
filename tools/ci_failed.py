"""Puts what went wrong on the run's page, where it can be read without opening the log.  python tools/ci_failed.py LOG

A unittest log: one note per failed test. Any other log: its last lines."""

import re
import sys

text = re.sub(r"\x1b\[[0-9;]*m", "", open(sys.argv[1], encoding="utf-8", errors="replace").read())
line = "={70}\n"
failed = re.findall(rf"^{line}((?:FAIL|ERROR): .+?)\n-{{70}}\n(.*?)(?=^{line}|^-{{70}}\nRan |\Z)", text, re.M | re.S)


def note(title: str, body: str) -> None:
    def esc(s: str) -> str:
        return s.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::error title={esc(title)[:150].replace(':', '%3A').replace(',', '%2C')}::{esc(body.strip())}")


for head, body in failed[:9]:
    note(head, body.strip()[-1600:])
if len(failed) > 9:
    print("also failed: " + ", ".join(h for h, _ in failed[9:]))
if not failed:
    note("the end of the log", text.strip()[-3500:])
