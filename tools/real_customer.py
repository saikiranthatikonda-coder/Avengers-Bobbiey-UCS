"""A new customer's computer, for real (v11.2). Only on a test machine (CI=true): it downloads the listening part and the speech model.

1  activate, stop, start again, also under another computer name and with another network card: the key goes on working and the install ID stays
2  a key kept by v11.1.0 and older (bound to name and network card) goes on working after the update
3  the microphone: off on a new computer; the first press only says how much has to be fetched, the second one fetches it, starts it and is remembered
4  BUCS stays quick while all that is loading
5  the switch to the local network opens and closes at once
"""

import base64
import json
import os
import platform
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

if os.environ.get("CI") != "true":
    sys.exit("only on a test machine: this downloads several hundred MB")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import harness                                                # noqa: E402
import licensing                                              # noqa: E402
from cryptography.hazmat.primitives import serialization as ser                  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

ROWS = []
OLD = '''
import platform as _p, uuid as _u
_p.node = lambda: "ANOTHER-NAME"
_u.getnode = lambda: 0x02DEADBEEF01
'''


def note(what, ok, detail=""):
    ROWS.append((bool(ok), what, detail))
    print(("OK   " if ok else "FAIL ") + what + " · " + str(detail)[:400], flush=True)


class Customer:
    def __init__(self):
        self.s = harness.IsolatedServer(owner=False)
        plain = self.s.env
        self.s.env = lambda: {k: v for k, v in plain().items() if k != "JARVIS_VOICE"}      # nobody has written anything into a settings file
        harness.copy_app(self.s.dir)
        self.key = Ed25519PrivateKey.generate()
        self.pub = base64.urlsafe_b64encode(self.key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)).decode().rstrip("=")
        f = self.s.dir / "licensing.py"
        f.write_text(f.read_text(encoding="utf-8").replace(licensing.PUBLIC_KEY, self.pub), encoding="utf-8")

    def issue(self, iid):
        d = self.s.dir / "shop"
        d.mkdir(exist_ok=True)
        pem = d / "k.pem"
        pem.write_bytes(self.key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        os.environ["BUCS_OWNER"] = "1"
        o = licensing.Licensing(path=d / "none.json", public_key=self.pub, signing_key=pem, issued=d / "i.json", kept=d / "kept.json")
        return o.issue("Example Person", days=31, iid=iid)["key"]

    def ask(self, path, body=None, wait=60):
        r = urllib.request.Request(self.s.base + path, None if body is None else json.dumps(body).encode(), {"content-type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=wait) as f:
                return json.load(f)
        except urllib.error.HTTPError as e:
            return {"ok": False, "http": e.code, **json.loads(e.read() or b"{}")}

    def again(self, other=False):
        """Stop it and start it again with the same folder; other: as if the computer had another name and another network card."""
        f = self.s.dir / "main.py"
        t = f.read_text(encoding="utf-8").replace(OLD, "")
        f.write_text(t.replace("import asyncio\n", "import asyncio\n" + OLD, 1) if other else t, encoding="utf-8")
        self.s.restart()


def main():
    c = Customer()
    c.s.start(copy=False)
    try:
        lic = c.ask("/api/license")
        iid = lic["install_id"]
        note("a new computer is locked and shows its install ID", not lic["paid"] and len(iid) == 11, iid)
        note("nothing works without a key", c.ask("/api/status").get("http") == 402)
        r = c.ask("/api/license/activate", {"key": c.issue(iid)})
        note("the key unlocks it", r.get("ok"), r)
        c.again()
        lic = c.ask("/api/license")
        note("the second start stays unlocked", lic["paid"] and lic["install_id"] == iid, lic.get("install_id"))
        c.again(other=True)
        lic = c.ask("/api/license")
        note("also under another name and with another network card", lic["paid"] and lic["install_id"] == iid, lic.get("install_id"))
        # v11.1.0 and older: the key was bound to the name and the network card, and no install.json existed
        c.again()
        (c.s.dir / ".update" / "install.json").unlink(missing_ok=True)
        old = sorted(licensing.old_ids())[0]
        (c.s.dir / "license.json").write_text(json.dumps({"key": c.issue(old)}), encoding="utf-8")
        c.again()
        lic = c.ask("/api/license")
        note("a key of an older version goes on working after the update", lic["paid"], {k: lic.get(k) for k in ("install_id", "elsewhere")})

        v = c.ask("/api/voice/power")
        note("the microphone is off on a new computer", v["state"] == "off" and v["need_mb"] > 300, v["line"])
        v = c.ask("/api/voice/power", {"on": True})
        note("the first press only says how much", v["ok"] is False and "MB" in v["error"], v["error"])
        t0, slow, seen = time.time(), 0.0, []
        c.ask("/api/voice/power", {"on": True, "fetch": True})
        while time.time() - t0 < 300:
            t1 = time.time()
            v = c.ask("/api/voice/power")
            slow = max(slow, time.time() - t1)
            if not seen or seen[-1] != v["state"]:
                seen.append(v["state"])
                print(f"   {time.time() - t0:5.0f} s  {v['line']}", flush=True)
            if v["state"] in ("on", "wait", "error") or v["state"] == "off":
                break
            time.sleep(0.25)
        note("the second press fetches, starts and listens", v["state"] in ("on", "wait"), f"{' → '.join(seen)} in {time.time() - t0:.0f} s: {v['line']}")      # a rented machine has no microphone: then it says so
        if v["state"] not in ("on", "wait"):
            note("what its log says", False, c.s.log()[-1500:])
        note("BUCS answers all the while", slow < 3, f"slowest answer {slow * 1000:.0f} ms")
        note("the conversation knows it", c.ask("/api/conversation").get("voice_running") is True)
        c.again()
        v = c.ask("/api/voice/power")
        note("the choice is remembered at the next start", v["on"], v["line"])
        v = c.ask("/api/voice/power", {"on": False})
        note("and it goes off at once", v["state"] == "off" and c.ask("/api/conversation").get("voice_running") is False, v["line"])

        n = c.ask("/api/network/open", {"on": True})
        got = ""
        for u in n.get("urls", []):
            try:
                with urllib.request.urlopen(u + "/login", timeout=5) as f:
                    got = f"{f.status} {u.split(':')[1][2:].split('.')[0]}.x"
            except Exception as e:                               # noqa: BLE001
                got = type(e).__name__
        note("open to the network, at once", n["on"] and (got.startswith("200") or not n["urls"]), got or n["line"])
        if n.get("urls"):
            try:
                urllib.request.urlopen(n["urls"][0] + "/api/status", timeout=5)
                note("without a password nobody gets further", False)
            except urllib.error.HTTPError as e:
                note("without a password nobody gets further", e.code in (401, 403), e.code)
            c.ask("/api/network/open", {"on": False})
            try:
                urllib.request.urlopen(n["urls"][0] + "/login", timeout=3)
                note("closed again", False)
            except OSError:
                note("closed again", True)
    except Exception:                                            # noqa: BLE001
        note("the check itself", False, traceback.format_exc()[-900:])
        print(c.s.log()[-3000:], flush=True)
    finally:
        c.s.stop()
    text = "%0A".join(f"{'✓' if ok else '✗'} {w}: {str(d)[:260] if ok else str(d)[-1500:]}".replace("\n", " ") for ok, w, d in ROWS)
    print(f"::notice title=A new customer · {platform.system()} {platform.release()} {platform.machine()}::{text}", flush=True)
    sys.exit(0 if all(r[0] for r in ROWS) else 1)


if __name__ == "__main__":
    main()
