"""v10 · quick, honest answers: devices without PowerShell, stopped local programs noticed at once."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import nethttp  # noqa: E402
import peripherals  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Listening(unittest.TestCase):
    def ask(self, url, wait=0.25):
        t = time.perf_counter()
        r = asyncio.run(nethttp.listening(url, wait))
        return r, time.perf_counter() - t

    def test_nobody_there_is_known_quickly(self):
        p = free_port()
        for host in ("127.0.0.1", "localhost"):
            up, took = self.ask(f"http://{host}:{p}/v1")
            self.assertFalse(up, host)
            self.assertLess(took, 1.5, host)                     # the system itself takes over two seconds on Windows

    def test_a_program_that_listens_is_found_even_when_bucs_is_busy(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(5)
        self.addCleanup(s.close)
        url = f"http://127.0.0.1:{s.getsockname()[1]}"
        self.assertTrue(self.ask(url)[0])
        self.assertTrue(self.ask(url.replace("127.0.0.1", "localhost"))[0])

        async def busy():
            job = asyncio.ensure_future(nethttp.listening(url, 0.01))
            await asyncio.sleep(0)
            time.sleep(0.3)                                       # something holds the event loop far longer than the waiting time
            return await job
        self.assertTrue(asyncio.run(busy()))

    def test_other_computers_are_never_judged_or_contacted(self):
        with mock.patch.object(nethttp, "socket", mock.Mock(socket=mock.Mock(side_effect=AssertionError("must not connect")))):
            for url in ("https://api.example.com/v1", "http://192.0.2.7:11434", "http://my-other-pc:1234/v1"):
                self.assertTrue(asyncio.run(nethttp.listening(url)), url)

    def test_local_ai_answers_at_once_when_ollama_is_stopped_and_notices_the_start(self):
        import computeruse_models as cm
        import llm_local
        p = free_port()
        llm = llm_local.LocalLLM(base_url=f"http://127.0.0.1:{p}/v1", model="x", isolated=True)

        async def all_():
            t = time.perf_counter()
            self.assertEqual(await llm.list_models(), [])
            self.assertEqual(await llm.running(), [])
            self.assertFalse(await llm.probe())
            with mock.patch.dict(cm._ollama_cache, {"ts": 0.0, "models": [], "error": ""}):
                self.assertEqual(await cm.ollama_vision_models(llm.base_url), ([], "Ollama not reachable"))
            return time.perf_counter() - t
        self.assertLess(asyncio.run(all_()), 3.0)                 # four refused connections took over eight seconds

        from http.server import BaseHTTPRequestHandler, HTTPServer

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                b = json.dumps({"models": [{"name": "small", "size": 2e9, "size_vram": 0, "context_length": 4096}], "data": [{"id": "small"}]}).encode()
                self.send_response(200)
                self.send_header("content-length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):
                pass
        time.sleep(1.1)                                           # "nobody there" is remembered for one second
        srv = HTTPServer(("127.0.0.1", p), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertEqual([m["name"] for m in asyncio.run(llm.running())], ["small"])      # no 30 s of "nothing loaded" after the start
        self.assertTrue(asyncio.run(llm.probe()))


BT = "BTHENUM\\DEV_0011223344\\7&1"


class Devices(unittest.TestCase):
    FOUND = [{"cls": "Monitor", "name": "Generic Monitor", "id": "DISPLAY\\X", "ok": True, "connected": None},
             {"cls": "Bluetooth", "name": "Radio", "id": "USB\\VID_1&PID_2\\5", "ok": True, "connected": None},
             {"cls": "Bluetooth", "name": "Headset", "id": BT, "ok": True, "connected": True},
             {"cls": "Bluetooth", "name": "Headset", "id": "BTHLE\\DEV_0011223344\\8", "ok": True, "connected": True},
             {"cls": "Bluetooth", "name": "Old phone", "id": "BTHENUM\\DEV_99\\7", "ok": True, "connected": False},
             {"cls": "Camera", "name": "Front camera", "id": "USB\\CAM", "ok": False, "connected": None},
             {"cls": "Camera", "name": "Front camera", "id": "USB\\CAM2", "ok": True, "connected": None},
             {"cls": "AudioEndpoint", "name": "", "id": "SWD\\A", "ok": True, "connected": None}]

    def windows(self, classes=None):
        return [d for d in self.FOUND if classes is None or d["cls"] in classes]

    def test_only_what_is_here_now_first_things_first(self):
        with mock.patch.object(peripherals, "windows", self.windows), mock.patch.object(peripherals.os, "name", "nt"):
            got = peripherals.scan()
        self.assertEqual([d["name"] for d in got], ["Front camera", "Radio", "Headset", "Generic Monitor"])      # the paired phone is elsewhere
        self.assertEqual(set(got[0]), {"name", "cls", "ok"})                                                     # no device ids leave the module
        self.assertFalse(got[0]["ok"])

    def test_connected_is_not_the_same_as_paired(self):
        with mock.patch.object(peripherals, "windows", self.windows):
            b = peripherals.bluetooth()
        self.assertEqual((b["paired"], b["connected"], [a["name"] for a in b["adapters"]]), (2, ["Headset"], ["Radio"]))

    def test_a_failure_is_an_empty_list_not_a_crash(self):
        with mock.patch.object(peripherals, "windows", side_effect=OSError("no")), mock.patch.object(peripherals.os, "name", "nt"):
            self.assertEqual(peripherals.scan(), [])

    def test_linux_reads_its_own_files(self):
        root = Path(tempfile.mkdtemp())
        for f, t in (("sys/class/video4linux/video0/name", "HD Webcam\n"), ("proc/asound/cards", " 0 [PCH]: HDA-Intel - HDA Intel PCH\n      at 0x1 irq 1\n"),
                     ("sys/block/sda/device/model", "FAST SSD\n"), ("sys/block/loop0/size", "0"),
                     ("sys/class/drm/card0-HDMI-A-1/status", "connected\n"), ("sys/class/drm/card0-DP-1/status", "disconnected\n")):
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_text(t, encoding="utf-8")
        self.assertEqual([(d["cls"], d["name"]) for d in peripherals._linux(root)],
                         [("Camera", "HD Webcam"), ("AudioEndpoint", "HDA Intel PCH"), ("DiskDrive", "FAST SSD"), ("Monitor", "HDMI-A-1")])

    def test_mac_reads_the_system_report(self):
        out = json.dumps({"SPCameraDataType": [{"_name": "FaceTime HD Camera"}],
                          "SPBluetoothDataType": [{"controller_properties": {}, "device_connected": [{"AirPods": {}}], "device_not_connected": [{"Old mouse": {}}]}],
                          "SPAudioDataType": [{"_items": [{"_name": "MacBook Speakers"}, {"_name": "MacBook Microphone"}]}],
                          "SPDisplaysDataType": [{"_name": "Apple M3", "spdisplays_ndrvs": [{"_name": "Color LCD"}]}]})
        with mock.patch.object(peripherals.subprocess, "run", return_value=mock.Mock(stdout=out)):
            self.assertEqual(sorted(d["name"] for d in peripherals._mac()),
                             ["AirPods", "Color LCD", "FaceTime HD Camera", "MacBook Microphone", "MacBook Speakers"])

    @unittest.skipUnless(os.name == "nt", "asks Windows itself")
    def test_windows_answers_in_well_under_a_second(self):
        peripherals.scan()
        t = time.perf_counter()
        got = peripherals.scan()
        self.assertLess(time.perf_counter() - t, 1.0)             # PowerShell took about three
        self.assertTrue(all(d["name"] and d["cls"] in peripherals.KINDS for d in got))

    def test_nothing_starts_powershell_for_a_device_list_any_more(self):
        for f in ("main.py", "connectivity.py", "devices_link.py", "peripherals.py"):
            self.assertNotIn("Get-PnpDevice", (ROOT / f).read_text(encoding="utf-8"), f)
        node = (ROOT / "node_probe.py").read_text(encoding="utf-8")
        self.assertLess(node.index("return peripherals.scan()"), node.index("Get-PnpDevice"))      # only a lone node still needs it


if __name__ == "__main__":
    unittest.main()
