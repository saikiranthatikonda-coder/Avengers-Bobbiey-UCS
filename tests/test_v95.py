"""v9.5: one-click ONVIF cameras (snapshot URI over signed SOAP), instant OSINT start from the
saved state, README assets. Offline: the camera is a mock transport."""
import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import devicemesh as dm  # noqa: E402

GETCAP = ('<s:Envelope><s:Body><tds:GetCapabilitiesResponse><tds:Capabilities><tt:Media><tt:XAddr>http://192.168.1.64/onvif/Media</tt:XAddr>'
          '</tt:Media></tds:Capabilities></tds:GetCapabilitiesResponse></s:Body></s:Envelope>')
PROFILES = '<s:Envelope><s:Body><trt:GetProfilesResponse><trt:Profiles token="Profile_1" fixed="true"><tt:Name>main</tt:Name></trt:Profiles></trt:GetProfilesResponse></s:Body></s:Envelope>'
SNAP = ('<s:Envelope><s:Body><trt:GetSnapshotUriResponse><trt:MediaUri><tt:Uri>http://192.168.1.64/onvif-http/snapshot?Profile_1&amp;x=1</tt:Uri>'
        '</trt:MediaUri></trt:GetSnapshotUriResponse></s:Body></s:Envelope>')
JPEG = b"\xff\xd8" + b"1" * 3000 + b"\xff\xd9"


class Onvif(unittest.TestCase):
    def test_wsse_digest_never_sends_password(self):
        h = dm.wsse_header("admin", "s3cret", nonce=b"0123456789abcdef", created="2026-12-01T10:00:00.000Z")
        self.assertNotIn("s3cret", h)
        want = base64.b64encode(hashlib.sha1(b"0123456789abcdef" + b"2026-12-01T10:00:00.000Z" + b"s3cret").digest()).decode()
        self.assertIn(want, h)

    def test_parsers(self):
        self.assertEqual(dm.parse_media_xaddr(GETCAP), "http://192.168.1.64/onvif/Media")
        self.assertEqual(dm.parse_profile_token(PROFILES), "Profile_1")
        self.assertEqual(dm.parse_snapshot_uri(SNAP), "http://192.168.1.64/onvif-http/snapshot?Profile_1&x=1")

    def _mesh(self, handler):
        import httpx
        return dm.Mesh({}, store=Path(tempfile.mkdtemp()) / "m.json", transport=httpx.MockTransport(handler))

    def test_one_click_add(self):
        import asyncio
        import httpx
        seen = []

        def handler(req):
            body = req.content.decode() if req.method == "POST" else ""
            seen.append((req.method, req.url.path, "s3cret" in body))
            if "GetCapabilities" in body:
                return httpx.Response(200, text=GETCAP)
            if "GetProfiles" in body:
                return httpx.Response(200, text=PROFILES)
            if "GetSnapshotUri" in body:
                return httpx.Response(200, text=SNAP)
            if req.method == "GET" and "snapshot" in req.url.path:
                return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"}) if req.headers.get("authorization") else httpx.Response(401)
            return httpx.Response(404)
        m = self._mesh(handler)
        m.onvif = {"items": [{"host": "192.168.1.64", "xaddrs": ["http://192.168.1.64/onvif/device_service"], "name": "Front Door", "hardware": "DS-2CD"}]}
        with mock.patch.object(dm.devices_net, "vet_host", return_value="192.168.1.64"):
            r = asyncio.run(m.onvif_add("192.168.1.64", "", "admin", "s3cret"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["camera"]["name"], "Front Door")
        self.assertFalse(any(leak for _, _, leak in seen))                       # password never in a SOAP body
        self.assertTrue(m.onvif["items"][0]["added"])
        self.assertNotIn("s3cret", json.dumps(m.snapshot()))

    def test_refuses_snapshot_on_another_host(self):
        import asyncio
        import httpx

        def handler(req):
            body = req.content.decode()
            if "GetCapabilities" in body:
                return httpx.Response(200, text=GETCAP)
            if "GetProfiles" in body:
                return httpx.Response(200, text=PROFILES)
            return httpx.Response(200, text=SNAP.replace("192.168.1.64", "203.0.113.5"))
        m = self._mesh(handler)
        with mock.patch.object(dm.devices_net, "vet_host", return_value="192.168.1.64"):
            uri, why = asyncio.run(m.onvif_snapshot_uri("http://192.168.1.64/onvif/device_service", "a", "b"))
        self.assertIsNone(uri)
        self.assertIn("another host", why)

    def test_bad_login_is_reported(self):
        import asyncio
        import httpx
        m = self._mesh(lambda req: httpx.Response(401, text="<s:Fault>NotAuthorized</s:Fault>"))
        with mock.patch.object(dm.devices_net, "vet_host", return_value="192.168.1.64"):
            uri, why = asyncio.run(m.onvif_snapshot_uri("http://192.168.1.64/onvif/device_service", "a", "wrong"))
        self.assertIsNone(uri)
        self.assertIn("refused the username or password", why)


class OsintInstantStart(unittest.TestCase):
    def test_saved_state_is_shown_as_cached(self):
        import osint
        d = Path(tempfile.mkdtemp())
        f = d / "osint_state.json"
        f.write_text(json.dumps({"pulse": {"conflict": {"label": "CONFLICT", "articles": [{"title": "x", "mentions": ["Sudan"], "ts": 1}], "fetched_at": 100}},
                                 "pulse_meta": {"status": "ok", "fetched_at": 100}, "mil": {"airborne": 40, "fetched_at": 90},
                                 "baseline": {"days": {"2026-11-28": {"Sudan": 2}, "2026-11-29": {"Sudan": 4}}}}))
        with mock.patch.object(osint, "STATE_CACHE", f):
            o = osint.Osint({})
        s = o.snapshot()
        self.assertEqual((s["pulse_meta"]["status"], s["military"]["status"], s["military"]["airborne"]), ("cached", "cached", 40))
        self.assertEqual(o.baseline["Sudan"]["cp_avg"], 3.0)
        self.assertIn("saved", o.summary())                                    # cached data is labelled with its age


if __name__ == "__main__":
    unittest.main()
