"""EYES, the models · PaddleOCR (PP-OCRv6) and YOLO on plain onnxruntime (v10).

The official pipelines need PaddlePaddle, PyTorch and OpenCV: gigabytes, for a few steps around the networks. Those steps are
written here with numpy and Pillow, so reading text costs a 6 MB model and nothing else.

* Reader   finds text (DBNet) and reads it (CTC), upright or rotated, and knows where every word is, so SIDEKICK can click it.
* Detector runs YOLOX (Apache-2.0, offered as an add-on) or a YOLO .onnx file the owner supplies. It recognises the three
           output layouts in use: YOLOX, Ultralytics v8 to v12, and the newer ones that need no box filtering (YOLO26).
"""

from __future__ import annotations

import ast
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

THREADS = max(2, min(8, (os.cpu_count() or 4) // 2))
COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant stop_sign parking_meter bench bird cat "
        "dog horse sheep cow elephant bear zebra giraffe backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite "
        "baseball_bat baseball_glove skateboard surfboard tennis_racket bottle wine_glass cup fork knife spoon bowl banana apple sandwich "
        "orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed dining_table toilet tv laptop mouse remote keyboard "
        "cell_phone microwave oven toaster sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()


def session(path, threads: int = THREADS):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads, o.inter_op_num_threads, o.log_severity_level = threads, 1, 3
    o.add_session_config_entry("session.intra_op.allow_spinning", "0")           # give the processor back between pictures
    return ort.InferenceSession(str(path), o, providers=["CPUExecutionProvider"])


# ═══ TEXT ═══
@dataclass
class Line:
    text: str
    score: float
    box: tuple[int, int, int, int]                       # x0, y0, x1, y1 in the picture
    angle: float = 0.0
    marks: list[float] = field(default_factory=list)     # where each character sits along the line, 0..1

    def words(self) -> list[tuple[str, tuple[int, int, int, int]]]:
        """(word, box). Rotated lines give the whole line's box."""
        out, i = [], 0
        for w in self.text.split():
            i = self.text.index(w, i)
            j = i + len(w) - 1
            if self.angle or len(self.marks) != len(self.text):
                out.append((w, self.box))
            else:
                x0, y0, x1, y1 = self.box
                pad = (self.marks[j] - self.marks[i]) / max(1, 2 * (j - i)) if j > i else 0.5 * (y1 - y0) / max(1, x1 - x0) * 0.6
                a, b = max(0.0, self.marks[i] - pad), min(1.0, self.marks[j] + pad)
                out.append((w, (round(x0 + a * (x1 - x0)), y0, round(x0 + b * (x1 - x0)), y1)))
            i = j + 1
        return out


def components(mask) -> tuple:
    """Connected areas of a boolean picture from its horizontal runs: (row, start, end, label) arrays, labels 0..n-1."""
    d = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    row, a = np.nonzero(d == 1)
    b = np.nonzero(d == -1)[1]                            # same order: one end per start
    n = len(row)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = np.searchsorted(row, np.arange(mask.shape[0] + 1))
    al, bl = a.tolist(), b.tolist()
    for y in range(1, mask.shape[0]):
        i, j, ie, je = int(first[y - 1]), int(first[y]), int(first[y]), int(first[y + 1])
        while i < ie and j < je:
            if al[i] <= bl[j] and al[j] <= bl[i]:         # touching, corners included
                r, s = find(i), find(j)
                if r != s:
                    parent[max(r, s)] = min(r, s)
            if bl[i] < bl[j]:
                i += 1
            else:
                j += 1
    roots = np.array([find(i) for i in range(n)], dtype=np.int64)
    label = np.unique(roots, return_inverse=True)[1] if n else roots
    return row, a, b, label


class Reader:
    THRESH, BOX, UNCLIP = 0.2, 0.4, 1.4                   # from the model's own inference.yml
    LONG, HEIGHT, BATCH = 1920, 48, 12

    def __init__(self, folder) -> None:
        folder = Path(folder)
        self.det, self.rec = session(folder / "det.onnx"), session(folder / "rec.onnx")
        self.chars = [""] + load_chars(folder / "rec.yml") + [" "]
        self.name = "PP-OCRv6"

    def read(self, im, long: int | None = None) -> list[Line]:
        """Every line of text in a PIL picture, in reading order."""
        im = im.convert("RGB")
        boxes = self.find(im, long or self.LONG)
        return order([ln for ln in self.recognise(im, boxes) if ln.text.strip() and ln.score >= 0.5])

    def find(self, im, long: int) -> list[dict]:
        w, h = im.size
        k = min(1.0, long / max(w, h))
        if max(w, h) < 640:
            k = min(3.0, 640 / max(w, h))
        nw, nh = max(32, round(w * k / 32) * 32), max(32, round(h * k / 32) * 32)
        x = np.asarray(im.resize((nw, nh), 2), dtype=np.float32)[:, :, ::-1] / 255.0             # the model wants BGR
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        p = self.det.run(None, {self.det.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
        sx, sy = w / nw, h / nh
        row, a, b, lab = components(p > self.THRESH)
        if not len(row):
            return []
        n = int(lab.max()) + 1
        size = (b - a).astype(np.float64)
        area = np.bincount(lab, size, n)
        cx, cy = np.bincount(lab, size * (a + b - 1) / 2, n) / area, np.bincount(lab, size * row, n) / area
        x0, x1 = np.full(n, 1e9), np.full(n, -1.0)
        y0, y1 = np.full(n, 1e9), np.full(n, -1.0)
        np.minimum.at(x0, lab, a); np.maximum.at(x1, lab, b)
        np.minimum.at(y0, lab, row); np.maximum.at(y1, lab, row + 1)
        mx, dy = (a + b - 1) / 2 - cx[lab], row - cy[lab]
        sxx = np.bincount(lab, size * mx ** 2 + size * (size ** 2 - 1) / 12, n) / area
        syy, sxy = np.bincount(lab, size * dy ** 2, n) / area, np.bincount(lab, size * mx * dy, n) / area
        total = np.pad(p, ((1, 0), (1, 0))).astype(np.float64).cumsum(0).cumsum(1)
        out = []
        for i in np.argsort(-area)[:1500]:
            bw, bh = x1[i] - x0[i], y1[i] - y0[i]
            if min(bw, bh) < 3 or area[i] < 12:
                continue
            ang = 0.5 * math.atan2(2 * sxy[i], sxx[i] - syy[i])
            tilted = abs(math.degrees(ang)) > 3 and max(bw, bh) > 24 and min(bw, bh) > 8
            if not tilted:
                X0, X1, Y0, Y1 = int(x0[i]), int(x1[i]), int(y0[i]), int(y1[i])
                if (total[Y1, X1] - total[Y0, X1] - total[Y1, X0] + total[Y0, X0]) / (bw * bh) < self.BOX:
                    continue
                e = bw * bh * self.UNCLIP / (2 * (bw + bh))
                out.append({"box": (max(0, (x0[i] - e) * sx), max(0, (y0[i] - e) * sy), min(w, (x1[i] + e) * sx), min(h, (y1[i] + e) * sy)), "angle": 0.0})
            else:                                           # the smallest box along the text's own direction
                k_ = lab == i
                c, s = math.cos(ang), math.sin(ang)
                px, py = np.concatenate([a[k_], b[k_]]) - cx[i], np.concatenate([row[k_], row[k_]]) - cy[i]
                u, v = px * c + py * s, -px * s + py * c
                lw, lh = u.max() - u.min(), v.max() - v.min() + 1
                if lh < 3 or area[i] / (lw * lh) < 0.45:
                    continue
                e = lw * lh * self.UNCLIP / (2 * (lw + lh))
                mu, mv = (u.max() + u.min()) / 2, (v.max() + v.min()) / 2
                out.append({"center": ((cx[i] + mu * c - mv * s) * sx, (cy[i] + mu * s + mv * c) * sy),
                            "size": ((lw + 2 * e) * sx, (lh + 2 * e) * sy), "angle": ang,
                            "box": (max(0, (x0[i] - e) * sx), max(0, (y0[i] - e) * sy), min(w, (x1[i] + e) * sx), min(h, (y1[i] + e) * sy))})
        return out

    def crop(self, im, b: dict):
        """One line as an upright strip 48 pixels high."""
        H = self.HEIGHT
        if not b["angle"]:
            x0, y0, x1, y1 = (int(round(v)) for v in b["box"])
            x1, y1 = max(x1, x0 + 2), max(y1, y0 + 2)
            if (y1 - y0) > 1.8 * (x1 - x0) and (y1 - y0) > 40:                                   # written top to bottom
                part = im.crop((x0, y0, x1, y1)).rotate(90, expand=True)
                return part.resize((max(8, round(part.width * H / part.height)), H), 2)
            return im.resize((max(8, min(3200, round((x1 - x0) * H / (y1 - y0)))), H), 2, box=(x0, y0, x1, y1))
        (cx, cy), (lw, lh), t = b["center"], b["size"], b["angle"]
        W = max(8, min(3200, round(lw * H / lh)))
        c, s, kx, ky = math.cos(t), math.sin(t), lw / W, lh / H
        return im.transform((W, H), 0, (c * kx, -s * ky, cx - c * lw / 2 + s * lh / 2, s * kx, c * ky, cy - s * lw / 2 - c * lh / 2), 2)

    def recognise(self, im, boxes: list[dict]) -> list[Line]:
        strips = [self.crop(im, b) for b in boxes]
        idx = sorted(range(len(strips)), key=lambda i: strips[i].width)
        out: list = [None] * len(boxes)
        name = self.rec.get_inputs()[0].name
        for k in range(0, len(idx), self.BATCH):
            part = idx[k:k + self.BATCH]
            W = max(160, math.ceil(max(strips[i].width for i in part) / 32) * 32)
            x = np.zeros((len(part), 3, self.HEIGHT, W), np.float32)
            for j, i in enumerate(part):
                a = np.asarray(strips[i], dtype=np.float32)[:, :, ::-1].transpose(2, 0, 1)
                x[j, :, :, :a.shape[2]] = a / 127.5 - 1.0
            y = self.rec.run(None, {name: x})[0]
            best, prob = y.argmax(2), y.max(2)
            for j, i in enumerate(part):
                keep = (best[j] > 0) & (np.concatenate([[0], best[j][:-1]]) != best[j])
                t = np.nonzero(keep)[0]
                chars = [self.chars[c] if c < len(self.chars) else "" for c in best[j][t]]
                frac = np.minimum(1.0, (t + 0.5) * W / y.shape[1] / strips[i].width)
                text, marks = "".join(chars), [float(f) for f, c in zip(frac, chars) for _ in c]
                lead = len(text) - len(text.lstrip())
                clean = text.strip()
                out[i] = Line(clean, float(prob[j][t].mean()) if len(t) else 0.0, tuple(int(round(v)) for v in boxes[i]["box"]),
                              round(math.degrees(boxes[i]["angle"]), 1), marks[lead:lead + len(clean)])
        return out


def load_chars(path) -> list[str]:
    """The character list out of inference.yml. The file is a fixed, simple shape, so no YAML library is needed."""
    out, on = [], False
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        if raw.strip() == "character_dict:":
            on = True
        elif on:
            s = raw.strip()
            if not s.startswith("- "):
                if s == "-":
                    out.append("")
                    continue
                break
            v = s[2:]
            if len(v) >= 2 and v[0] == v[-1] == "'":
                v = v[1:-1].replace("''", "'")
            elif len(v) >= 2 and v[0] == v[-1] == '"':
                v = ast.literal_eval(v)
            out.append(v)
    if len(out) < 50:
        raise ValueError("the character list could not be read")
    return out


def order(lines: list[Line]) -> list[Line]:
    """Top to bottom; pieces at the same height left to right."""
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda l: (l.box[1] + l.box[3]) / 2):
        mid, high = (ln.box[1] + ln.box[3]) / 2, ln.box[3] - ln.box[1]
        if rows:
            r = rows[-1][0]
            if abs(mid - (r.box[1] + r.box[3]) / 2) < 0.5 * min(high, r.box[3] - r.box[1]):
                rows[-1].append(ln)
                continue
        rows.append([ln])
    return [ln for r in rows for ln in sorted(r, key=lambda l: l.box[0])]


def as_text(lines: list[Line], limit: int = 6000) -> str:
    """Lines as the page shows them: one row per height, wide gaps kept as " | "."""
    out, last = [], None
    for ln in lines:
        mid = (ln.box[1] + ln.box[3]) / 2
        if last is not None and abs(mid - last[0]) < 0.5 * (ln.box[3] - ln.box[1]) and ln.box[0] >= last[1] - 8:
            out[-1] += (" | " if ln.box[0] - last[1] > 1.5 * (ln.box[3] - ln.box[1]) else " ") + ln.text
        else:
            out.append(ln.text)
        last = (mid, ln.box[2])
    s = "\n".join(out)
    return s if len(s) <= limit else s[:limit] + "…"


def _plain(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def locate(lines: list[Line], want: str) -> list[tuple[float, tuple[int, int, int, int], str]]:
    """Where `want` is written: (certainty, box, the text there), best first."""
    from difflib import SequenceMatcher
    w = _plain(want)
    if not w:
        return []
    n = len(want.split())
    out = []
    for ln in lines:
        if _plain(ln.text) == w:
            out.append((ln.score, ln.box, ln.text))
            continue
        ws = ln.words()
        for i in range(len(ws) - n + 1):
            part = ws[i:i + n]
            got = " ".join(p[0] for p in part)
            r = 1.0 if _plain(got) == w else SequenceMatcher(None, _plain(got), w).ratio() if len(w) >= 5 else 0.0
            if r >= 0.85:
                b = [p[1] for p in part]
                out.append((0.9 * r * ln.score, (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)), got))
    return sorted(out, key=lambda t: -t[0])


# ═══ OBJECTS ═══
class Detector:
    def __init__(self, path) -> None:
        self.net = session(path)
        i = self.net.get_inputs()[0]
        self.input = i.name
        self.size = i.shape[2] if isinstance(i.shape[2], int) else 640
        self.half = "float16" in i.type
        meta = self.net.get_modelmeta().custom_metadata_map or {}
        self.names = COCO
        if meta.get("names"):
            got = ast.literal_eval(meta["names"])
            self.names = [got[k] for k in sorted(got)] if isinstance(got, dict) else list(got)
        self.yolox = "names" not in meta and "yolox" in Path(path).name.lower()
        self.name = ("YOLOX" if self.yolox else str(meta.get("description") or "YOLO")[:40])

    def see(self, im, least: float = 0.35) -> list[dict]:
        """[{name, score, box}] for a PIL picture, most certain first."""
        im, S = im.convert("RGB"), self.size
        w, h = im.size
        k = min(S / w, S / h)
        nw, nh = max(1, round(w * k)), max(1, round(h * k))
        ox, oy = (0, 0) if self.yolox else ((S - nw) // 2, (S - nh) // 2)
        x = np.full((S, S, 3), 114, np.float32)
        x[oy:oy + nh, ox:ox + nw] = np.asarray(im.resize((nw, nh), 2), np.float32)
        x = x[:, :, ::-1] if self.yolox else x / 255.0                             # YOLOX: BGR 0..255, the others RGB 0..1
        x = x.transpose(2, 0, 1)[None].copy()
        y = np.asarray(self.net.run(None, {self.input: x.astype(np.float16) if self.half else x})[0], np.float32)[0]
        if self.yolox:
            grid = np.concatenate([np.stack([g.ravel() for g in np.meshgrid(np.arange(S // s), np.arange(S // s))], 1).repeat(1, 0) for s in (8, 16, 32)])
            step = np.concatenate([np.full(((S // s) ** 2, 1), s) for s in (8, 16, 32)])
            xy, wh = (y[:, :2] + grid) * step, np.exp(np.clip(y[:, 2:4], -10, 10)) * step
            score, box = y[:, 4:5] * y[:, 5:], np.concatenate([xy - wh / 2, xy + wh / 2], 1)
        elif y.ndim == 2 and y.shape[1] == 6 and y.shape[0] <= 1000:                # already filtered: x0 y0 x1 y1 score class
            box, best, cls = y[:, :4], y[:, 4], y[:, 5].astype(int)
            score = None
        else:                                                                       # boxes as columns: 4 + one score per class
            y = y.T if y.shape[0] < y.shape[1] else y
            box = np.concatenate([y[:, :2] - y[:, 2:4] / 2, y[:, :2] + y[:, 2:4] / 2], 1)
            score = y[:, 4:4 + len(self.names)]
        if score is not None:
            cls = score.argmax(1)
            best = score[np.arange(len(score)), cls]
        keep = best >= least
        box, best, cls = box[keep], best[keep], cls[keep]
        out = []
        for i in _nms(box, best, cls):
            b = [(box[i, 0] - ox) / k, (box[i, 1] - oy) / k, (box[i, 2] - ox) / k, (box[i, 3] - oy) / k]
            b = [int(max(0, min(v, lim))) for v, lim in zip(b, (w, h, w, h))]
            out.append({"name": str(self.names[cls[i]]).replace("_", " ") if cls[i] < len(self.names) else f"thing {cls[i]}", "score": round(float(best[i]), 2), "box": b})
        return out


def _nms(box, score, cls, iou: float = 0.5) -> list[int]:
    """Of boxes on the same thing keep the most certain one."""
    order_ = np.argsort(-score)[:400]
    area = np.maximum(0, box[:, 2] - box[:, 0]) * np.maximum(0, box[:, 3] - box[:, 1])
    out: list[int] = []
    while len(order_):
        i, rest = int(order_[0]), order_[1:]
        out.append(i)
        lt, rb = np.maximum(box[i, :2], box[rest, :2]), np.minimum(box[i, 2:], box[rest, 2:])
        inter = np.prod(np.maximum(0, rb - lt), 1)
        order_ = rest[~((inter / np.maximum(1e-6, area[i] + area[rest] - inter) > iou) & (cls[rest] == cls[i]))]
    return out


def timed(fn, *a) -> tuple:
    t = time.perf_counter()
    r = fn(*a)
    return r, round((time.perf_counter() - t) * 1000)
