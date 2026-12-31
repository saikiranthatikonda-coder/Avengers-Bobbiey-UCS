"""Publish a BUCS version upgrade to every install (owner machine only).

    1. bump VERSION, commit your changes (tests green)
    2. python tools/release.py --notes "What changed" --notes "Another change"
    3. git add docs && git commit -m "release vX.Y.Z" && git push

The package is built from the committed HEAD (git archive), hashed, and the
manifest is signed with license_signing.key, so installs accept only releases
you signed. Installs see "Update available" within 12 hours (or on CHECK NOW).
"""

import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import updater  # noqa: E402

# app files only: the website, tests, owner tooling, planning docs and owner-only
# scripts never reach a customer (keep in sync with .gitattributes export-ignore)
EXCLUDE = ["docs", "tests", "tools", "android", "ios", "desktop.png", ".claude", ".github", ".gitignore", ".gitattributes",
           "ARCHITECTURE.md", "CLAUDE.md", "MIGRATION.md", "PROJECT_CONTEXT.md", "ROADMAP.md", "SAAS_PLAN.md",
           "restore-data.ps1", "restore-data.sh"]
KEEP = 2   # packages kept on the site (the latest is all an install needs)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.rstrip()      # only the end: `status` lines start with a blank


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes", action="append", default=[], help="release note line (repeat)")
    ap.add_argument("--allow-dirty", action="store_true")
    a = ap.parse_args()

    key = ROOT / "license_signing.key"
    if not key.exists():
        sys.exit("license_signing.key not found: releases can only be signed on the owner's machine")
    dirty = [l for l in git("status", "--porcelain").splitlines()
             if not l[3:].startswith("docs/")]
    if dirty and not a.allow_dirty:
        sys.exit("commit your changes first (uncommitted: " + ", ".join(l[3:] for l in dirty[:5]) + ")")
    version = git("show", "HEAD:VERSION").strip()
    apk = ROOT / "docs" / "releases" / "bucs-android.apk"             # README, website and MOBILE COMMAND link to it
    sys.path.insert(0, str(ROOT / "tools"))
    import android_sign
    try:
        android_sign.check(apk.read_bytes())
    except (OSError, ValueError) as e:
        sys.exit(f"docs/releases/bucs-android.apk is missing or not signed ({e}): python tools/android_sign.py <unsigned.apk> docs/releases/bucs-android.apk")
    of = android_sign.version(apk.read_bytes())                        # the app may be older than this release, but only if nothing of it changed since
    if of != version and (not git("tag", "-l", "v" + of) or git("diff", "--stat", "v" + of, "HEAD", "--", "android")):
        sys.exit(f"the signed app is version {of or 'unknown'}, but android/ changed since then: build and sign it for {version}")
    built = git("log", "-1", "--format=%ct", "--", "docs/releases/bucs-android.apk") or "0"
    if git("status", "--porcelain", "--", "docs/releases/bucs-android.apk") == "" and int(git("log", "-1", "--format=%ct", "--", "android", "mobilesections.py") or 0) > int(built):
        print("note: android/ or mobilesections.py changed after the published app was built. An older app keeps working; build a new one if the change is meant for it.")
    if not a.notes:
        sys.exit("add at least one --notes line: customers see these in the update prompt")

    pkg_dir = ROOT / "docs" / "releases"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    pkg = pkg_dir / f"bucs-{version}.zip"
    spec = ["."] + [f":!{e}" for e in EXCLUDE]
    subprocess.run(["git", "archive", "--format=zip", "-o", str(pkg), "HEAD", "--", *spec], cwd=ROOT, check=True)
    data = pkg.read_bytes()
    manifest = {
        "kind": "bucs-release", "version": version,
        "date": datetime.date.today().isoformat(), "commit": git("rev-parse", "--short", "HEAD"),
        "notes": a.notes, "url": f"releases/{pkg.name}",
        "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
    }
    signed = updater.sign_manifest(manifest, key)
    assert updater.verify_manifest(signed), "signature self-check failed"
    (ROOT / "docs" / "releases.json").write_text(json.dumps(signed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # the website's download button: the same clean files inside a BUCS/ folder (updates use root paths)
    subprocess.run(["git", "archive", "--format=zip", "--prefix=BUCS/", "-o", str(pkg_dir / "bucs-latest.zip"),
                    "HEAD", "--", *spec], cwd=ROOT, check=True)
    old = sorted((p for p in pkg_dir.glob("bucs-*.zip") if p.stem != "bucs-latest"),
                 key=lambda p: updater.vtuple(p.stem[5:]), reverse=True)
    for stale in old[KEEP:]:
        stale.unlink()
    print(f"release v{version} ({manifest['commit']}) · {len(data) / 1024:.0f} KB · sha256 {manifest['sha256'][:12]}…")
    print("now: git add docs && git commit -m \"release v%s\" && git push" % version)


if __name__ == "__main__":
    main()
