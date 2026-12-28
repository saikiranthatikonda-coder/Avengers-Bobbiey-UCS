"""Public website guards: one source, honest claims."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DOCS = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")


class Website(unittest.TestCase):
    def test_github_pages_is_the_only_website(self):
        # v9.0: Netlify was removed; docs/ on GitHub Pages is the single public site
        self.assertFalse((ROOT / "site").exists(), "the legacy Netlify mirror site/ must not come back")
        self.assertFalse((ROOT / "netlify.toml").exists())
        self.assertFalse((ROOT / ".github" / "workflows" / "netlify.yml").exists())
        self.assertNotIn("netlify.app", DOCS)

    def test_the_bar_shows_the_height_only_where_it_has_room(self):
        """Eight links and the camera height are wider than the bar of a laptop: the Download button once hung outside it."""
        css = (ROOT / "docs" / "assets" / "bucs-site.css").read_text(encoding="utf-8")
        self.assertEqual(css.count("html.imm-on .cb-alt{display:block}"), 1)
        self.assertRegex(css, r"@media\(min-width:1500px\)\{html\.imm-on \.cb-alt\{display:block\}#nav\.cb\{width:min\(1330px")

    def test_published_prices_match_billing_editions(self):
        from billing import EDITIONS
        shown = re.findall(r'pc-name">([^<]+)</div>\s*<div class="pc-price">([^<]+)', DOCS)
        self.assertEqual([(n.strip().lower(), p.strip().lower()) for n, p in shown],
                         [(e["name"].lower(), e["price"].lower()) for e in EDITIONS])

    def test_no_live_billing_claim_while_payments_are_demo(self):
        self.assertNotIn("live subscription editions", DOCS)

    def test_one_plan_only(self):
        self.assertNotIn("Every edition is live", DOCS)
        self.assertEqual(DOCS.count('class="pc-name"'), 1)

    def test_upi_payment_config_is_honest(self):
        import json
        cfg = json.loads((ROOT / "docs" / "payments.json").read_text(encoding="utf-8"))
        self.assertEqual((cfg["method"], cfg["currency"]), ("upi", "INR"))
        # privacy: no UPI ID / payee name as text anywhere the site serves, only QR images
        for k in ("upi_id", "payee_name", "vpa"):
            self.assertNotIn(k, cfg)
        self.assertNotRegex(DOCS + json.dumps(cfg), r"[\w.\-]+@(axl|ybl|ibl|okaxis|okhdfcbank|okicici|oksbi|paytm|upi)")
        self.assertNotIn("upi://", DOCS)
        for months in cfg["prices"]:
            self.assertTrue((ROOT / "docs" / cfg["qr"][months]).exists())
        # exactly two plans, identical in payments.json, billing.py and on the page
        from billing import EDITIONS
        plans = {str(p["months"]): p["price_num"] for p in EDITIONS[0]["plans"]}
        self.assertEqual(plans, {"1": 149, "12": 1499})
        self.assertEqual({k: int(v) for k, v in cfg["prices"].items()}, plans)
        self.assertIn("₹149 · 1 month", DOCS); self.assertIn("₹1,499 · 12 months", DOCS)
        self.assertEqual(DOCS.count('<option value="'), 2)
        self.assertNotIn("lemonsqueezy", DOCS.lower())

    def test_published_release_is_signed_and_matches_its_package(self):
        import hashlib, json
        import updater
        rel = ROOT / "docs" / "releases.json"
        if not rel.exists():
            self.skipTest("no release published yet")
        m = json.loads(rel.read_text(encoding="utf-8"))
        self.assertTrue(updater.verify_manifest(m), "releases.json signature must verify against PUBLIC_KEY")
        pkg = (ROOT / "docs" / m["url"]).read_bytes()
        self.assertEqual((hashlib.sha256(pkg).hexdigest(), len(pkg)), (m["sha256"], m["size"]))

    def test_live_product_has_install_path_not_early_access(self):
        low = DOCS.lower()
        for gone in ("early access", "waitlist", "design partner"):
            self.assertNotIn(gone, low)
        self.assertIn('id="get"', DOCS)
        self.assertIn("releases/bucs-latest.zip", DOCS)              # the clean customer package
        self.assertIn("Start BUCS.cmd", DOCS)
        self.assertTrue((ROOT / "Start BUCS.cmd").exists())        # ...and it really ships in the repo


class TheFrontPage(unittest.TestCase):
    """README.md is the first thing people see on GitHub: its pictures and links exist, and its art is what the tool draws."""

    def test_every_picture_and_file_it_names_exists(self):
        s = (ROOT / "README.md").read_text(encoding="utf-8")
        names = re.findall(r'src="([^"]+)"', s) + re.findall(r"\]\(([^)#]+)", s) + re.findall(r'href="([^"#]+)"', s)
        local = [n for n in names if not n.startswith("http")]
        self.assertGreater(len(local), 20)
        self.assertEqual([n for n in local if not (ROOT / n).is_file()], [])

    def test_the_pictures_are_the_tools_own(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("readme_art", ROOT / "tools" / "readme_art.py")
        art = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(art)
        for name, svg in (("banner", art.banner()), ("flow", art.flow())):
            self.assertEqual((ROOT / f"docs/assets/readme/{name}.svg").read_text(encoding="utf-8"), svg, name)
            self.assertNotIn("http", svg.replace('xmlns="http://www.w3.org/2000/svg"', ""), "nothing from outside")
        self.assertEqual(len(art.ARMY), 10)


if __name__ == "__main__":
    unittest.main()
