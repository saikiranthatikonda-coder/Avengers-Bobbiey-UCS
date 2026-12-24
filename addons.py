"""ADD-ONS · the optional AI parts of BUCS (v10): one page, one click each, removable.

BUCS stays small. Text reading, object detection, extra voices and browser control need model files or programs that not
everybody wants, so nothing here is fetched on its own. Each part shows what it is, where it comes from, its licence and its
size; the owner presses ADD on the computer BUCS runs on, and only then is it downloaded.

* Files come from the projects' own pages at a fixed version and must match the SHA-256 written below, or they are refused.
* Everything lands in .update/addons/<id>/. REMOVE deletes exactly that folder and nothing else.
* Licences matter because BUCS is sold: AGPL and GPL code is never part of BUCS. Piper (GPL-3.0) is an add-on the owner
  installs, runs as its own program in its own folder and is spoken to over HTTP. Ultralytics YOLO (AGPL-3.0) is not offered;
  BUCS uses YOLOX (Apache-2.0), and also runs a YOLO .onnx file the owner brings (eyes.py).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import shutil
import sys
import time
from importlib.util import find_spec
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

ROOT = Path(__file__).parent
HOME = ROOT / ".update" / "addons"
HF = "https://huggingface.co"
NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}


def _ocr(det: tuple, rec: tuple) -> list[tuple]:
    out = []
    for name, (model, rev, size, sha, ysize, ysha) in (("det", det), ("rec", rec)):
        base = f"{HF}/PaddlePaddle/PP-OCRv6_{model}_onnx/resolve/{rev}"
        out += [(f"{name}.onnx", f"{base}/inference.onnx", size, sha), (f"{name}.yml", f"{base}/inference.yml", ysize, ysha)]
    return out


def _voice(path: str, name: str, *files: tuple) -> list[tuple]:
    base = f"{HF}/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/{path}"
    return [(f"{name}{ext}" if ext else "MODEL_CARD", f"{base}/{name + ext if ext else 'MODEL_CARD'}", size, sha) for ext, size, sha in files]


PIPER_WEB = ["flask==3.1.3", "werkzeug==3.1.9", "jinja2==3.1.6", "click==8.5.1", "itsdangerous==2.2.0", "blinker==1.9.0",
             "markupsafe==3.0.4", "colorama==0.4.6"]

CATALOG: dict[str, dict] = {
    "voice": {
        "name": "Listening", "what": "Speech recognition and live speech detection: Whisper and Silero VAD, on this computer.",
        "kind": "pip", "mb": 85, "by": "OpenAI · SYSTRAN · Silero Team", "licence": "MIT", "url": "https://github.com/openai/whisper",
        "packages": ["faster-whisper==1.1.0", "sounddevice==0.5.1", "numpy==2.2.0", "onnxruntime==1.20.1"], "deps": True,
        "modules": ["faster_whisper", "sounddevice", "numpy", "onnxruntime"], "restart": True,
        "note": "The speech model itself (about 480 MB) is fetched by Whisper the first time it listens."},
    "ocr-fast": {
        "name": "Read text · fast", "what": "Reads the text on your screen, in photos and in documents. 50 languages, small and quick.",
        "kind": "files", "by": "PaddlePaddle (PaddleOCR)", "licence": "Apache-2.0", "url": "https://github.com/PaddlePaddle/PaddleOCR",
        "needs": ["onnxruntime", "numpy", "PIL"],
        "files": _ocr(("tiny_det", "2ba1506c0380b8f0b03dd142459aac66d4421f6c", 1780590,
                       "193bab7a04fca699a6c82e6abb5b81bdb28177f0abd4062552b04908dafb19f8", 883,
                       "3ac018be6f97499a08faa3bbdeb33640968d9307f6736d152902747a9f259593"),
                      ("tiny_rec", "2612ab37152ae0a677521bae4e1e3d4fb4cf7c30", 4462639,
                       "9ef676d6ed3c88256a2d92c640c44f25b0c40947e111b14b8be8f594091563e6", 55571,
                       "66170210bad538e83fff3c4a3867e547d6bf20b50d64b20347c4b913f3034ea1"))},
    "ocr": {
        "name": "Read text · accurate", "what": "The larger PaddleOCR reader, for small print and photographed documents.",
        "kind": "files", "by": "PaddlePaddle (PaddleOCR)", "licence": "Apache-2.0", "url": "https://github.com/PaddlePaddle/PaddleOCR",
        "needs": ["onnxruntime", "numpy", "PIL"],
        "files": _ocr(("small_det", "28fe5895c24fd108c19eb3e8479f4ab385fbfc62", 9880512,
                       "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e", 885,
                       "193f435274bf9f0b5f71a929bbfbcf148282df7e633b34e7c373e8f44741b516"),
                      ("small_rec", "b8f84f0b80c529de40b4fbb3544b84fa7233a513", 21159378,
                       "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634", 150579,
                       "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1"))},
    "pdf": {
        "name": "Open PDF files", "what": "Lets BUCS read PDF documents, scanned ones included.",
        "kind": "pip", "mb": 4, "by": "pypdfium2 · PDFium", "licence": "BSD-3-Clause / Apache-2.0", "url": "https://github.com/pypdfium2-team/pypdfium2",
        "packages": ["pypdfium2==5.16.0"], "deps": False, "modules": ["pypdfium2"]},
    "objects": {
        "name": "See objects", "what": "Finds 80 kinds of things in the camera picture: people, laptops, cups, phones, cars…",
        "kind": "files", "by": "Megvii (YOLOX)", "licence": "Apache-2.0", "url": "https://github.com/Megvii-BaseDetection/YOLOX",
        "needs": ["onnxruntime", "numpy", "PIL"],
        "files": [("yolox_tiny.onnx", "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx", 20219662,
                   "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7")]},
    "piper": {
        "name": "Piper voices", "what": "Natural voices that work without the internet. A separate program that BUCS starts and talks to.",
        "kind": "pip", "mb": 36, "by": "Open Home Foundation (Piper)", "licence": "GPL-3.0-or-later (separate program)",
        "url": "https://github.com/OHF-Voice/piper1-gpl", "needs": ["onnxruntime", "numpy"], "private": True,
        "packages": ["piper-tts==1.9.2", "pathvalidate==3.3.1", *PIPER_WEB], "deps": False, "modules": []},
    "piper-northern": {
        "name": "Voice · Northern (UK, male)", "what": "A calm British voice for Piper.", "kind": "files", "after": "piper",
        "by": "openslr.org/83", "licence": "CC BY-SA 4.0", "url": "http://www.openslr.org/83/",
        "files": _voice("en/en_GB/northern_english_male/medium", "en_GB-northern_english_male-medium",
                        (".onnx", 63221984, "41199d55776c142c151e018cf77bea80ca5f01b7b834f81cd781df5b751bf2fb"),
                        (".onnx.json", 6267, "0159d481609238e47e31114496d004b86d7b49d1f95a81adfb6e5ff758d99013"),
                        ("", 447, "a27eec63b7d43f040b0a691c15a3d9a2aeceab266768290efcb30584a6af832f"))},
    "piper-norman": {
        "name": "Voice · Norman (US, male)", "what": "A deep American voice for Piper.", "kind": "files", "after": "piper",
        "by": "Bryce Beattie · LibriVox", "licence": "Public domain", "url": "https://brycebeattie.com/files/tts/",
        "files": _voice("en/en_US/norman/medium", "en_US-norman-medium",
                        (".onnx", 63531379, "b9739443232a80a59c7d18810dd856899bf16a7964725f5ab81ea49b1351cb71"),
                        (".onnx.json", 4968, "6c2db7f558a4a8deb9fe822583c1c5105f6c4e834dd0f9de8ad17a888ee9fe1d"),
                        ("", 528, "60eaf4d10009d1bd4a1aa555d337dae00f60421d72fee415b9139a021e7cb5d0"))},
    "piper-telugu": {
        "name": "Voice · Telugu", "what": "A Telugu voice for Piper.", "kind": "files", "after": "piper",
        "by": "Google · openslr.org/66", "licence": "CC BY-SA 4.0", "url": "https://openslr.org/66/",
        "files": _voice("te/te_IN/google/medium", "te_IN-google-medium",
                        (".onnx", 76829619, "fee5f3cb88cb8658172b27e06e931da20fe4edb6b82138dbb9f3c3ccba7316d0"),
                        (".onnx.json", 6981, "f318848e8a58054258e7e7e106662c57a59311d23650ce884bd80924a6d86ff8"),
                        ("", 470, "18bf450fa386e8c5637875675c23173b81f370b177f5c5ec3f416059c360bd8b"))},
    "browser": {
        "name": "Browser hands", "what": "Works in web pages for you: opens, reads, fills in and clicks, and asks before anything that matters.",
        "kind": "npm", "mb": 19, "by": "Microsoft (Playwright MCP)", "licence": "Apache-2.0", "url": "https://github.com/microsoft/playwright-mcp",
        "packages": ["@playwright/mcp@0.0.88"], "note": "Needs Node.js 20 or newer. Uses the Chrome or Edge you already have, with its own separate profile."},
}

BUSY: dict[str, dict] = {}                                  # id -> {pct, step}


def folder(aid: str) -> Path:
    if aid not in CATALOG:
        raise KeyError(aid)
    return HOME / aid


def path(aid: str, name: str) -> Path:
    return folder(aid) / name


def _has(mod: str) -> bool:
    try:
        return find_spec(mod) is not None                    # never imports a heavy library just to look
    except Exception:
        return False


def link() -> None:
    """Python packages added by the owner become importable. BUCS's own copies always win."""
    for aid, a in CATALOG.items():
        p = str(HOME / aid / "site")
        if a["kind"] == "pip" and not a.get("private") and p not in sys.path and os.path.isdir(p):
            sys.path.append(p)


def installed(aid: str) -> bool:
    a = CATALOG[aid]
    if a["kind"] == "files":
        return all(os.path.isfile(p := folder(aid) / f[0]) and os.path.getsize(p) == f[2] for f in a["files"])
    if a.get("modules"):
        return all(_has(m) for m in a["modules"])
    try:
        return json.loads((folder(aid) / "installed.json").read_text(encoding="utf-8")).get("packages") == a["packages"]
    except (OSError, ValueError):
        return False


def node() -> tuple[str | None, str | None]:
    """(node, npm's own script) so that npm runs without a shell."""
    n = shutil.which("node")
    if not n:
        return None, None
    here = Path(n).resolve().parent
    for c in (here / "node_modules/npm/bin/npm-cli.js", here.parent / "lib/node_modules/npm/bin/npm-cli.js",
              Path("/usr/share/nodejs/npm/bin/npm-cli.js"), Path("/usr/lib/node_modules/npm/bin/npm-cli.js")):
        if c.is_file():
            return n, str(c)
    return n, None


def blocked(aid: str) -> str | None:
    """Why this part can't be added yet, in plain words."""
    a = CATALOG[aid]
    if a.get("after") and not installed(a["after"]):
        return f"add “{CATALOG[a['after']]['name']}” first"
    if [m for m in a.get("needs", ()) if not _has(m)]:
        return "add “Listening” first (it brings the AI runtime this uses)" if aid != "voice" else None
    if a["kind"] == "npm" and None in node():
        return "Node.js 20 or newer is needed (nodejs.org)"
    return None


def view(aid: str) -> dict:
    a = CATALOG[aid]
    mb = a.get("mb") or round(sum(f[2] for f in a["files"]) / 1e6, 1)
    have = installed(aid)
    return {"id": aid, "name": a["name"], "what": a["what"], "by": a["by"], "licence": a["licence"], "url": a["url"], "mb": mb,
            "installed": have, "own": have and (HOME / aid).is_dir(), "blocked": None if have else blocked(aid), "note": a.get("note", ""),
            "after": a.get("after"), "busy": BUSY.get(aid), "restart": bool(a.get("restart"))}


# ── adding and removing ──────────────────────────────────────────────────────
class Refused(Exception):
    pass


async def fetch(files: list[tuple], dest: Path, progress=None) -> None:
    """Download to a side folder; a file that does not match its checksum never gets its real name."""
    import httpx
    total, got = sum(f[2] for f in files), 0
    dest.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30, read=60), headers={"User-Agent": "BUCS"}) as c:
        for name, url, size, sha in files:
            tmp, h, n = dest / (name + ".part"), hashlib.sha256(), 0
            try:
                async with c.stream("GET", url) as r:
                    if r.status_code != 200:
                        raise Refused(f"{url.split('/')[2]} answered {r.status_code}")
                    with open(tmp, "wb") as f:
                        async for chunk in r.aiter_bytes(1 << 18):
                            n += len(chunk)
                            if n > size:
                                raise Refused(f"{name} is larger than expected")
                            h.update(chunk)
                            await asyncio.to_thread(f.write, chunk)
                            if progress:
                                await progress(round((got + n) * 100 / total), f"downloading {name}")
                if n != size or h.hexdigest() != sha:
                    raise Refused(f"{name} does not match its checksum, so it was thrown away")
                os.replace(tmp, dest / name)
                got += n
            finally:
                tmp.unlink(missing_ok=True)


async def _run(args: list, cwd: Path, limit_s: float) -> None:
    env = {**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONNOUSERSITE": "1", "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1"}
    p = await asyncio.create_subprocess_exec(*map(str, args), cwd=str(cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, **NOWIN)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), limit_s)
    except asyncio.TimeoutError:
        p.kill()
        raise Refused("it took too long; check the internet connection and try again")
    if p.returncode:
        last = [ln for ln in out.decode(errors="ignore").splitlines() if ln.strip()][-1:] or ["no message"]
        raise Refused(last[0][:200])


def python_exe() -> str:
    p = Path(sys.executable)                                  # the desktop app runs pythonw.exe, which has no output
    q = p.with_name("python.exe")
    return str(q if p.name.lower() == "pythonw.exe" and q.exists() else p)


async def install(aid: str, progress=None) -> None:
    a, dest = CATALOG[aid], folder(aid)
    why = blocked(aid)
    if why:
        raise Refused(why)
    free = shutil.disk_usage(ROOT).free / 1e6
    if free < view(aid)["mb"] * 4 + 200:
        raise Refused("not enough free disk space")
    if a["kind"] == "files":
        await fetch(a["files"], dest, progress)
        return
    dest.mkdir(parents=True, exist_ok=True)
    if progress:
        await progress(None, "installing " + a["packages"][0])
    if a["kind"] == "pip":
        await _run([python_exe(), "-m", "pip", "install", "--no-input", "--only-binary", ":all:", "--upgrade", "--target", dest / "site",
                    *([] if a["deps"] else ["--no-deps"]), *a["packages"]], dest, 900)
        link()
        import importlib
        importlib.invalidate_caches()
    else:
        n, npm = node()
        (dest / "package.json").write_text('{"private": true}', encoding="utf-8")
        await _run([n, npm, "install", "--ignore-scripts", "--no-audit", "--no-fund", "--omit=dev", "--save-exact", *a["packages"]], dest, 600)
    (dest / "installed.json").write_text(json.dumps({"packages": a["packages"], "at": int(time.time())}), encoding="utf-8")


def remove(aid: str) -> bool:
    d = folder(aid)
    if not d.is_dir():
        return False
    shutil.rmtree(d)
    return True


# ── feature module ───────────────────────────────────────────────────────────
class Pick(BaseModel):
    id: str


def build_router(ctx) -> APIRouter:
    link()
    r = APIRouter()
    st = ctx["state"]

    def deny(request: Request) -> JSONResponse | None:
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "OBSERVER role: only the commander can add or remove parts"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "parts can only be added or removed on the computer BUCS runs on"}, status_code=403)
        return None

    @r.get("/api/addons")
    async def ad_list():
        items = await asyncio.to_thread(lambda: [view(k) for k in CATALOG])
        return {"ok": True, "items": items, "system": f"{platform.system()} {platform.machine()}"}

    @r.post("/api/addons/install")
    async def ad_install(p: Pick, request: Request):
        no = deny(request)
        if no:
            return no
        if p.id not in CATALOG:
            return JSONResponse({"ok": False, "error": "unknown part"}, status_code=404)
        if p.id in BUSY:
            return {"ok": True, "started": False}
        why = await asyncio.to_thread(blocked, p.id)
        if why:
            return JSONResponse({"ok": False, "error": why}, status_code=409)
        hub, last = st["hub"], [0.0]
        BUSY[p.id] = {"pct": 0, "step": "starting"}

        async def progress(pct, step):
            BUSY[p.id] = {"pct": pct, "step": step}
            if time.time() - last[0] > 0.4:
                last[0] = time.time()
                await hub.broadcast({"type": "addon", "id": p.id, "pct": pct, "step": step})

        async def job():
            err = ""
            try:
                await install(p.id, progress)
            except Refused as e:
                err = str(e)
            except Exception as e:
                err = f"{type(e).__name__}: {str(e)[:160]}"
            BUSY.pop(p.id, None)
            name = CATALOG[p.id]["name"]
            await ctx["audit"]("addon.install", f"{p.id}: {err or 'added'}")
            await hub.broadcast({"type": "addon", "id": p.id, "done": True, "ok": not err, "error": err})
            await hub.broadcast({"type": "log", "level": "warn" if err else "info",
                                 "msg": f"add-ons: {name} " + (f"could not be added: {err}" if err else "added")})
        job_task = asyncio.create_task(job())
        st.setdefault("addon_jobs", set()).add(job_task)
        job_task.add_done_callback(st["addon_jobs"].discard)
        return {"ok": True, "started": True}

    @r.post("/api/addons/remove")
    async def ad_remove(p: Pick, request: Request):
        no = deny(request)
        if no:
            return no
        if p.id not in CATALOG or p.id in BUSY:
            return JSONResponse({"ok": False, "error": "that part can't be removed now"}, status_code=409)
        for stop in st.get("addon_release", {}).get(p.id, ()):  # whoever has the files open lets go first
            await stop()
        try:
            gone = await asyncio.to_thread(remove, p.id)
        except OSError as e:
            return JSONResponse({"ok": False, "error": f"some files are in use ({e.strerror}); restart BUCS and try again"}, status_code=409)
        await ctx["audit"]("addon.remove", p.id)
        await st["hub"].broadcast({"type": "addon", "id": p.id, "done": True, "ok": True, "removed": True})
        return {"ok": True, "removed": gone}

    return r


def on_release(state: dict, aid: str, fn) -> None:
    """A module that holds an add-on's files open registers how to let go of them."""
    state.setdefault("addon_release", {}).setdefault(aid, []).append(fn)
