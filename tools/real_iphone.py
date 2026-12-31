"""Uses the iPhone app like a person would, on Apple's simulator (GitHub's machines, .github/workflows/ios.yml).
    python tools/real_iphone.py <file.xctestrun> <simulator> <folder for pictures> alone | pc | wifi
The taps are in ios/BUCSUITests/UseTests.swift. This is the other side: a real BUCS server in its own temporary folder (tests/harness.py, place: Pune), what a person does at the PC, and the report.
Part pc goes the whole way of ONE SCAN over https. Tailscale itself is played by three things that only a machine of its own should be given: an address 100.101.102.103 on the loopback, a name in /etc/hosts,
and an https door on port 443 with a certificate of a test authority that only the simulator trusts. So it runs on GitHub's machines only (or with BUCS_MAC_IS_MINE=1)."""
import http.server
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
IP, NAME, PC_IP = "100.101.102.103", "pc.tail1234.ts.net", "100.101.102.104"
SECRET = "test-only-4711"
LIMIT = 24 * 60                                                      # a run that is cut off tells nothing: end by itself before that


# ── the https door, run as root: python tools/real_iphone.py --door <certificate> <key> <port of BUCS> ──
def head(raw: bytes, ip: str) -> bytes:
    """The first lines of a request, with what Tailscale adds and without what a stranger could have written there."""
    lines = raw.split(b"\r\n")
    live = any(re.match(rb"(?i)upgrade:\s*websocket", x) for x in lines)
    keep = [x for x in lines[1:] if x and not re.match(rb"(?i)(x-forwarded-[a-z]+|forwarded|tailscale-[a-z-]+)\s*:" if live else rb"(?i)(x-forwarded-[a-z]+|forwarded|tailscale-[a-z-]+|connection)\s*:", x)]
    return b"\r\n".join([lines[0], *keep, b"X-Forwarded-For: " + ip.encode(), b"X-Forwarded-Proto: https", *([] if live else [b"Connection: close"]), b"", b""])


def door(cert: str, key: str, port: int) -> None:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    s = socket.create_server((IP, 443), backlog=64)

    def pump(a, b):
        try:
            while d := a.recv(65536):
                b.sendall(d)
        except OSError:
            pass
        for x in (a, b):
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def one(c, ip):
        try:
            c = ctx.wrap_socket(c, server_side=True)
            raw = b""
            while b"\r\n\r\n" not in raw and len(raw) < 65536:
                d = c.recv(65536)
                if not d:
                    return
                raw += d
            h, rest = raw.split(b"\r\n\r\n", 1)
            try:
                b = socket.create_connection(("127.0.0.1", port), timeout=5)
            except OSError:
                c.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")      # as Tailscale answers when BUCS is not running
                c.close()
                return
            b.settimeout(None)
            b.sendall(head(h, ip) + rest)
            threading.Thread(target=pump, args=(b, c), daemon=True).start()
            pump(c, b)
        except OSError:
            pass
    while True:
        c, a = s.accept()
        threading.Thread(target=one, args=(c, a[0]), daemon=True).start()


# ── on the Mac ──
notes, bad, T0 = [], 0, time.time()


def run(*a, wait=120, ok=True, **kw):
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True, timeout=wait, stdin=subprocess.DEVNULL, **kw)
    if ok and r.returncode:
        raise RuntimeError(f"{a[:4]}: {(r.stdout + r.stderr)[-600:]}")
    return r.stdout


def note(what, ok, seen=""):
    global bad
    bad += not ok
    notes.append(f"{'✓' if ok else '✗'} {what}" + (f": {seen}" if seen and not ok or seen and len(seen) < 240 else ""))
    print(f"{time.time() - T0:5.0f}s", notes[-1][:900], flush=True)


def report(title):
    """What was found, where it can be read without signing in: one annotation, the wrong ones first."""
    a = [n for n in notes if n[0] == "✗"] + [n for n in notes if n[0] != "✗"]
    esc = "%0A".join(x.replace("%", "%25").replace("\r", "").replace("\n", " ") for x in a)
    print(f"::{'error' if bad else 'notice'} title={title}::" + esc[:12000], flush=True)


READ = """import AppKit
import CoreImage
let i = NSImage(contentsOfFile: CommandLine.arguments[1])!
let r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 900, pixelsHigh: 900, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: r)
NSColor.white.setFill(); NSRect(x: 0, y: 0, width: 900, height: 900).fill(); i.draw(in: NSRect(x: 50, y: 50, width: 800, height: 800)); NSGraphicsContext.restoreGraphicsState()
let d = CIDetector(ofType: CIDetectorTypeQRCode, context: nil, options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])!
print((d.features(in: CIImage(bitmapImageRep: r)!).first as? CIQRCodeFeature)?.messageString ?? "")
"""


class World:
    """The PC and the person in front of it."""

    def __init__(self, part: str, sim: str, tmp: Path) -> None:
        import harness
        self.part, self.sim, self.tmp, self.harness, self.srv, self.door = part, sim, tmp, harness, None, None
        self.answers = {n[3:]: getattr(self, n) for n in dir(self) if n.startswith("do_")}

    def call(self, path, d=None):
        return json.load(urllib.request.urlopen(urllib.request.Request(self.srv.base + path, None if d is None else json.dumps(d).encode(), {"content-type": "application/json"}), timeout=30))

    def start(self) -> None:
        h, tmp = self.harness, self.tmp

        class Srv(h.IsolatedServer):
            def env(me):
                e = {**super().env(), "JARVIS_HOST": "0.0.0.0" if self.part == "wifi" else "127.0.0.1", "JARVIS_PORT": str(me.port)}
                e["PATH"] = f"{tmp / 'bin'}{os.pathsep}{e['PATH']}"
                return e
        self.srv = Srv(owner=True)
        if self.part == "wifi":
            self.srv.host = "0.0.0.0"
        # a program named tailscale: the PC and one phone in the same account
        (tmp / "bin").mkdir(parents=True, exist_ok=True)
        state = {"BackendState": "Running", "Self": {"UserID": 1, "HostName": "pc", "DNSName": NAME + ".", "TailscaleIPs": [PC_IP], "Online": True}, "CurrentTailnet": {"Name": "test"},
                 "Peer": {"k": {"ID": "n1", "UserID": 1, "HostName": "phone", "DNSName": "phone.tail1234.ts.net.", "OS": "iOS", "TailscaleIPs": [IP], "Online": True}}}
        (tmp / "status.json").write_text(json.dumps(state), encoding="utf-8")
        (tmp / "serve.json").write_text(json.dumps({"TCP": {"443": {"HTTPS": True}}, "Web": {NAME + ":443": {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{self.srv.port}"}}}}}), encoding="utf-8")
        t = tmp / "bin" / "tailscale"
        t.write_text(f'#!/bin/sh\ncase "$1" in status) cat "{tmp}/status.json";; serve) cat "{tmp}/serve.json";; *) exit 1;; esac\n', encoding="utf-8")
        t.chmod(0o755)
        h.copy_app(self.srv.dir)
        # only in the test's copy: the place, and a door through which the test asks a harmless question and reads the answer
        p, a = self.srv.dir / "main.py", "async def _resolve_geo() -> dict:\n"
        s = p.read_text(encoding="utf-8")
        assert a in s
        s = s.replace(a, a + '    return {"city": "Pune", "region": "Maharashtra", "country": "India", "lat": 18.52, "lon": 73.86, "isp": "Local network", "ip": None, "source": "ip"}\n', 1)
        s += '\n\n@app.post("/api/test/ask")\nasync def _test_ask(d: dict):\n    state["talk_pending"] = {"id": str(time.time_ns()), "name": "test", "args": {}, "desc": d["text"], "why": "", "ts": time.time(), "agent": "jarvis"}\n    state.pop("test_yes", None)\n    await state["hub"].broadcast({"type": "talk", "event": "ask"})\n    return {"ok": True}\n'
        s += '\n\n@app.post("/api/test/answer")\nasync def _test_answer():\n    return {"yes": state.get("test_yes")}\n'
        p.write_text(s, encoding="utf-8")
        p, a = self.srv.dir / "sidekick.py", '        c = await st["engine"].submit("yes" if d.yes else "no"'
        s = p.read_text(encoding="utf-8")
        assert a in s
        p.write_text(s.replace(a, '        if p["name"] == "test":\n            st["test_yes"] = d.yes\n            return {"ok": True}\n' + a, 1), encoding="utf-8")
        self.srv.start(copy=False)
        if self.part == "wifi":
            self.call("/api/auth/password", {"password": SECRET})
        if self.part == "pc":
            c = tmp / "cert"
            c.mkdir(exist_ok=True)
            run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-subj", "/CN=BUCS test authority", "-keyout", c / "ca.key", "-out", c / "ca.pem")
            run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={NAME}", "-keyout", c / "pc.key", "-out", c / "pc.csr")
            (c / "ext").write_text(f"subjectAltName=DNS:{NAME}\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n", encoding="utf-8")
            run("openssl", "x509", "-req", "-in", c / "pc.csr", "-CA", c / "ca.pem", "-CAkey", c / "ca.key", "-CAcreateserial", "-days", "30", "-extfile", c / "ext", "-out", c / "pc.pem")
            run("xcrun", "simctl", "keychain", self.sim, "add-root-cert", c / "ca.pem")
            run("sudo", "ifconfig", "lo0", "alias", IP)
            run("sudo", "sh", "-c", f"grep -q {NAME} /etc/hosts || echo '{IP} {NAME}' >> /etc/hosts; dscacheutil -flushcache; killall -HUP mDNSResponder || true")
            self.door = subprocess.Popen(["sudo", sys.executable, str(Path(__file__).resolve()), "--door", str(c / "pc.pem"), str(c / "pc.key"), str(self.srv.port)], stdin=subprocess.DEVNULL)
        time.sleep(12)                                              # the feeds come in

    def stop(self) -> None:
        if self.door:
            subprocess.run(["sudo", "pkill", "-f", "real_iphone.py --door"], check=False)
        if self.srv:
            self.srv.stop()

    # ── what the phone's test asks for ──
    def do_note(self, d):
        note(d["what"], bool(d["ok"]), str(d.get("seen") or ""))

    def do_time(self, d):
        return {"left": int(LIMIT - 5 * 60 - (time.time() - T0))}

    def do_code(self, d):
        """CONNECT A PHONE is pressed at the PC; its code is read out of the picture, as a camera does."""
        r = self.call("/api/mobile/pair", {"right": "control"})
        if not r.get("ok"):
            return r
        (self.tmp / "code.svg").write_text(r["qr"], encoding="utf-8")
        (self.tmp / "read.swift").write_text(READ, encoding="utf-8")
        said = run("xcrun", "swift", self.tmp / "read.swift", self.tmp / "code.svg", wait=140).strip()
        m = re.fullmatch(r"https://([a-z0-9.-]+)/pair#([\w-]{22})", said)
        note("the code on the PC can be read, and leads into the tailnet", bool(m) and m[1] == NAME)
        return {"link": f"bucs://pair?pc={m[1]}&t={m[2]}" if m else "", "said": len(said)}

    def do_phones(self, d):
        p = self.call("/api/mobile").get("phones") or []
        return {"n": len(p), "control": [x["control"] for x in p]}

    def do_card(self, d):
        return (self.call("/api/mobile").get("phones") or [{}])[0]

    def do_sections(self, d):
        import mobilesections
        return {"keys": list(mobilesections.BY)}

    def do_ask(self, d):
        return self.call("/api/test/ask", {"text": d["text"]})

    def do_answer(self, d):
        return self.call("/api/test/answer", {})

    def do_ring(self, d):
        return self.call("/api/mobile/ring", {"id": self.do_card({})["id"]})

    def do_file(self, d):
        self.sent = b"from the PC " * 40000
        r = urllib.request.Request(self.srv.base + "/api/tray/file", self.sent, {"content-type": "application/octet-stream", "X-To": self.do_card({})["id"], "X-Name": "from-pc.txt"})
        return json.load(urllib.request.urlopen(r, timeout=30))

    def do_saved(self, d):
        f = Path(run("xcrun", "simctl", "get_app_container", self.sim, "app.bucs", "data").strip()) / "Documents" / "from-pc.txt"
        return {"ok": f.exists() and f.read_bytes() == self.sent}

    def do_log(self, d):
        end = time.time() + float(d.get("wait") or 0)
        while (ok := d["has"] in self.srv.log_path.read_text(errors="replace")) is False and time.time() < end:
            time.sleep(1)
        return {"ok": ok}

    def do_tray(self, d):
        """What the phone sent: a text waits in the PC's list, a file lies in the test's own folder."""
        if d.get("file"):
            return {"ok": any(p.name.startswith(d["file"]) and p.stat().st_size > 1000 for p in (self.srv.dir / "received").glob("*"))}
        return {"ok": d["has"] in json.dumps(self.call("/api/tray"))}

    def do_stop(self, d):
        self.srv.proc.terminate()
        self.srv.proc.wait(timeout=30)

    def do_begin(self, d):
        self.srv.restart()

    def do_forget(self, d):
        for p in self.call("/api/mobile").get("phones") or []:
            self.call("/api/mobile/forget", {"id": p["id"]})

    def do_wifi(self, d):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))                              # asks the system which address it would use; nothing is sent
            return {"at": f"{s.getsockname()[0]}:{self.srv.port}", "password": SECRET}

    def do_waits(self, d):
        self.asked = (self.call("/api/mobile").get("waiting") or [{}])[0]
        return self.asked

    def do_allow(self, d):
        return self.call("/api/mobile/decide", {"id": self.asked["id"], "allow": "control"})


def main(xctestrun: str, sim: str, pics: str, part: str) -> int:
    import tempfile
    if part not in ("alone", "pc", "wifi"):
        sys.exit(__doc__)
    if sys.platform != "darwin" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("BUCS_MAC_IS_MINE") == "1"):
        sys.exit("This changes the machine's network names and a simulator. It runs on GitHub's Macs only.")
    out, tmp = Path(pics).resolve(), Path(tempfile.mkdtemp(prefix="bucs-iphone-"))
    out.mkdir(parents=True, exist_ok=True)
    w = World(part, sim, tmp)

    class Stage(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            what, d = self.path.strip("/"), json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            try:
                r = w.answers[what](d) or {"ok": True}
            except Exception as e:                                   # the phone's test goes on and says what it missed
                r = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                note(f"the PC's side: {what}", False, r["error"])
            b = json.dumps(r).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    try:
        if part != "alone":
            w.start()
        # a new app each time. What an earlier part left in the Keychain stays there, as on a real phone: the app must not take it up
        run("xcrun", "simctl", "uninstall", sim, "app.bucs", ok=False)
        run("xcrun", "simctl", "install", sim, Path(xctestrun).parent / "Debug-iphonesimulator" / "BUCS.app")
        for p in ("location", "contacts", "calendar", "microphone"):
            run("xcrun", "simctl", "privacy", sim, "grant", p, "app.bucs", ok=False)
        if part == "pc":                                             # these Macs draw the whole dashboard without a graphics chip: its moving pictures would take every core
            run("xcrun", "simctl", "spawn", sim, "defaults", "write", "com.apple.Accessibility", "ReduceMotionEnabled", "-bool", "true", ok=False)
        run("xcrun", "simctl", "location", sim, "set", "12.97,77.59")
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stage)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        env = {**os.environ, "TEST_RUNNER_STAGE": f"http://127.0.0.1:{s.server_address[1]}", "TEST_RUNNER_SHOTS": str(out)}
        log = out / "test.log"
        with open(log, "wb") as f:
            try:
                r = subprocess.run(["xcodebuild", "test-without-building", "-xctestrun", xctestrun, "-destination", f"id={sim}", f"-only-testing:BUCSUITests/UseTests/test{dict(alone='Alone', pc='PC', wifi='Wifi')[part]}",
                                    "-parallel-testing-enabled", "NO", "-resultBundlePath", str(tmp / "r.xcresult")], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=LIMIT)
                code = r.returncode
            except subprocess.TimeoutExpired:
                code = -1
        t = log.read_text(errors="replace")
        wrong = re.findall(r"error: .+", t)
        note("the test ran to its end", code == 0 and len(notes) > 4, "" if code == 0 else f"code {code} " + " / ".join(x[:260] for x in wrong[:4]) + ("" if wrong else t[-500:]))
        for n in Path.home().glob("Library/Logs/DiagnosticReports/BUCS*.ips"):
            note("no crash", False, crash(n.read_text(errors="replace")))
    except Exception as e:                                           # a broken test is a failed test
        import traceback
        traceback.print_exc()
        note("the test could be run", False, f"{type(e).__name__}: {e}")
    finally:
        if w.srv:
            shutil.copy(w.srv.log_path, out / "server.log")
        w.stop()
    report(f"IPHONE {part.upper()} {os.environ.get('IOS', '')}".strip())
    return 1 if bad else 0


def errors(path: str) -> None:
    """What went wrong in a log of xcodebuild, as notes on the run's page. Nothing found: its last lines (tools/ci_failed.py)."""
    t = Path(path).read_text(encoding="utf-8", errors="replace").replace(str(ROOT) + "/", "")
    found = list(dict.fromkeys(m[1].strip() for m in re.finditer(r"^(.*\berror: .+)$", t, re.M)))
    found.sort(key=lambda x: "swiftmacro" in x)                        # a mistake in what a macro wrote follows from one in the source
    if not found:
        subprocess.run([sys.executable, str(ROOT / "tools" / "ci_failed.py"), path], check=False)
        return
    packs = [""]
    for x in found:
        x = x[:420].replace("%", "%25") + "%0A"
        if len(packs[-1]) + len(x) > 3600:
            packs.append("")
        packs[-1] += x
    for i, x in enumerate(packs[:9]):
        print(f"::error title={len(found)} wrong, {i + 1} of {len(packs)}::{x}", flush=True)


def boot(path: str, ios: str = "", kind: str = "") -> None:
    """Starts an iPhone of the newest iOS (of that number) this Mac has, and writes its number down. kind "": the newest plain one; "e": 390 points wide; "SE": 375 points, with a button."""
    d = json.loads(run("xcrun", "simctl", "list", "devices", "available", "-j"))["devices"]
    k = max((k for k, v in d.items() if f"iOS-{ios}" in k and any(re.fullmatch(r"iPhone \d+", x["name"]) for x in v)), key=lambda k: [int(n) for n in re.findall(r"\d+", k)])
    if kind == "SE":
        kind = None
    x = max((x for x in d[k] if re.fullmatch(rf"iPhone \d+{kind}" if kind is not None else r"iPhone SE.*", x["name"])), key=lambda x: x["name"], default=None) or max((x for x in d[k] if re.fullmatch(r"iPhone \d+", x["name"])), key=lambda x: x["name"])
    run("xcrun", "simctl", "boot", x["udid"], ok=False)
    run("xcrun", "simctl", "bootstatus", x["udid"], "-b", wait=600)
    Path(path).write_text(x["udid"], encoding="utf-8")
    print(f"::notice title=SIMULATOR {ios}::{x['name']}, {k.split('.')[-1]}", flush=True)


def crash(t: str) -> str:
    """Where it fell, out of Apple's report."""
    try:
        d = json.loads(t.split("\n", 1)[1])
        th = d["threads"][d.get("faultingThread", 0)]
        return f"{d.get('exception', {}).get('type')} {d.get('asi') or ''} " + " < ".join(f"{f.get('symbol', '?')[:90]} {f.get('sourceFile', '')}:{f.get('sourceLine', '')}" for f in th["frames"][:14])
    except (ValueError, KeyError, IndexError):
        return t[:500]


if __name__ == "__main__":
    if sys.argv[1:2] == ["--door"]:
        door(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    elif sys.argv[1:2] == ["--errors"]:                              # <log of xcodebuild>
        errors(sys.argv[2])
    elif sys.argv[1:2] == ["--boot"]:                                # <file for the simulator's number> [iOS] [kind]
        boot(*sys.argv[2:5])
    elif len(sys.argv) == 5:
        sys.exit(main(*sys.argv[1:]))
    else:
        sys.exit(__doc__)
