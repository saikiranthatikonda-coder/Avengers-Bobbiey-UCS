"""UNZSTD · v11.1: opens Zstandard and Blosc pieces with plain Python, so BUCS needs no further package for NOAA's 31 weather runs.

Written from the public format description (RFC 8878; Blosc 1 chunk header). Only reading, no dictionaries. Broken or oversized data raise ValueError.
About a second per megabyte: call it in a thread, never on the event loop.
"""
from __future__ import annotations

MAX = 32 << 20
_LL = [(i, 0) for i in range(16)] + [(16, 1), (18, 1), (20, 1), (22, 1), (24, 2), (28, 2), (32, 3), (40, 3), (48, 4), (64, 6)] + [(1 << i, i) for i in range(7, 17)]
_ML = [(i + 3, 0) for i in range(32)] + [(35, 1), (37, 1), (39, 1), (41, 1), (43, 2), (47, 2), (51, 3), (59, 3), (67, 4), (83, 4), (99, 5)] + [((1 << i) + 3, i) for i in range(7, 17)]
_LLD = [4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1]
_MLD = [1, 4, 3, 2, 2, 2, 2, 2, 2] + [1] * 37 + [-1] * 7
_OFD = [1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1]


class _Back:
    """Bits read from the end of a stream towards its beginning. Before the beginning there are zeros."""

    def __init__(self, b: bytes):
        if not b or not b[-1]:
            raise ValueError("broken stream")
        self.b, self.p = bytes(8) + b, 64 + 8 * len(b) - 9 + b[-1].bit_length()

    def take(self, n: int) -> int:
        if not n:
            return 0
        p = self.p = self.p - n
        if p < 0:
            raise ValueError("broken stream")
        return int.from_bytes(self.b[p >> 3:(p >> 3) + 8], "little") >> (p & 7) & (1 << n) - 1


def _table(norm: list[int], log: int) -> list[tuple[int, int, int]]:
    """Finite state table: state → (symbol, bits to read, base of the next state)."""
    size, high = 1 << log, (1 << log) - 1
    sym, nxt = [0] * size, []
    for s, c in enumerate(norm):
        nxt.append(1 if c == -1 else c)
        if c == -1:
            sym[high] = s
            high -= 1
    step, at = (size >> 1) + (size >> 3) + 3, 0
    for s, c in enumerate(norm):
        for _ in range(max(0, c)):
            sym[at] = s
            at = at + step & size - 1
            while at > high:
                at = at + step & size - 1
    if at:
        raise ValueError("broken table")
    out = []
    for s in sym:
        x = nxt[s]
        nxt[s] += 1
        n = log + 1 - x.bit_length()
        out.append((s, n, (x << n) - size))
    return out


def _norm(b: bytes, i: int, top: int, most: int) -> tuple[list[int], int, int]:
    """The packed description of a table → (counts, log, position after it)."""
    v, p = int.from_bytes(b[i:i + 512], "little"), 4
    log = (v & 15) + 5
    if log > top:
        raise ValueError("broken table")
    left, out = (1 << log) + 1, []
    while left > 1:
        if len(out) > most:
            raise ValueError("broken table")
        n = left.bit_length()
        x, low = v >> p & (1 << n) - 1, (1 << n - 1) - 1
        spare = (1 << n) - 1 - left
        if x & low < spare:
            x, p = x & low, p + n - 1
        else:
            x, p = x - spare if x > low else x, p + n
        x -= 1
        left -= abs(x)
        out.append(x)
        while not x:
            z = v >> p & 3
            p += 2
            out += [0] * z
            if z != 3:
                break
    if left != 1:
        raise ValueError("broken table")
    return out, log, i + (p + 7 >> 3)


def _huffman(b: bytes, i: int) -> tuple[tuple[list, int], int]:
    """The tree of the letters → ((table: next bits → (letter, bits), longest code), position after it)."""
    h = b[i]
    i += 1
    if h >= 128:
        n = h - 127
        w = [b[i + k // 2] >> (0 if k & 1 else 4) & 15 for k in range(n)]
        i += n + 1 >> 1
    else:
        norm, log, j = _norm(b, i, 6, 255)
        t, r, w = _table(norm, log), _Back(b[j:i + h]), []
        i += h
        s = [r.take(log), r.take(log)]
        k = 0
        while True:                                                      # two states in turn; the stream ends when a state cannot be refilled
            a, n, base = t[s[k]]
            w.append(a)
            if len(w) > 255:
                raise ValueError("broken tree")
            if r.p - n < 64:
                w.append(t[s[1 - k]][0])
                break
            s[k] = base + r.take(n)
            k = 1 - k
    total = sum(1 << x - 1 for x in w if x)
    if not total:
        raise ValueError("broken tree")
    top = total.bit_length()
    rest = (1 << top) - total
    if rest & rest - 1 or top > 12:
        raise ValueError("broken tree")
    w.append(rest.bit_length())
    table = []
    for x in range(1, top + 1):
        for s, y in enumerate(w):
            if y == x:
                table += [(s, top + 1 - x)] * (1 << x - 1)
    return (table, top), i


def _letters(b: bytes, n: int, tree: tuple[list, int]) -> bytearray:
    table, top = tree
    r = _Back(b)
    d, p, mask, out = r.b, r.p, (1 << top) - 1, bytearray()
    add, load, per = out.append, int.from_bytes, 48 // top
    while n > 0:
        q = p - 48
        if q < 0:
            raise ValueError("broken stream")
        w, have = load(d[q >> 3:(q >> 3) + 7], "little") >> (q & 7) & 0xffffffffffff, 48
        for _ in range(per if per < n else n):
            s, k = table[w >> have - top & mask]
            add(s)
            have -= k
        n -= per
        p = q + have
    if p != 64:
        raise ValueError("broken stream")
    return out


def _block(b: bytes, out: bytearray, st: dict, start: int) -> None:
    h, kind, f = b[0], b[0] & 3, b[0] >> 2 & 3
    if kind < 2:
        k = (1, 2, 1, 3)[f]
        n = int.from_bytes(b[:k], "little") >> (4 if f & 1 else 3)
        if n > 131072:
            raise ValueError("block too large")
        lit, i = (b[k:k + n], k + n) if kind == 0 else (b[k:k + 1] * n, k + 1)
    else:
        k, bits = ((3, 10), (3, 10), (4, 14), (5, 18))[f]
        v = int.from_bytes(b[:k], "little") >> 4
        n, c = v & (1 << bits) - 1, v >> bits
        if n > 131072:
            raise ValueError("block too large")
        i, end = k, k + c
        if kind == 2:
            st["tree"], i = _huffman(b, i)
        if not st.get("tree"):
            raise ValueError("no tree")
        if f == 0:
            lit = _letters(b[i:end], n, st["tree"])
        else:
            z = [int.from_bytes(b[i + 2 * j:i + 2 * j + 2], "little") for j in range(3)]
            i, part, lit = i + 6, n + 3 >> 2, bytearray()
            z.append(end - i - sum(z))
            for j, size in enumerate(z):
                lit += _letters(b[i:i + size], part if j < 3 else n - 3 * part, st["tree"])
                i += size
        i = end
    if len(lit) != n:
        raise ValueError("broken letters")
    h = b[i]
    i += 1
    if h < 128:
        n = h
    elif h < 255:
        n, i = (h - 128 << 8) + b[i], i + 1
    else:
        n, i = b[i] + (b[i + 1] << 8) + 0x7f00, i + 2
    if n:
        modes = b[i]
        i += 1
        for name, sh, std, log, top, most in (("ll", 6, _LLD, 6, 9, 35), ("of", 4, _OFD, 5, 8, 31), ("ml", 2, _MLD, 6, 9, 52)):
            m = modes >> sh & 3
            if m == 0:
                st[name] = (_table(std, log), log)
            elif m == 1:
                st[name], i = ([(b[i], 0, 0)], 0), i + 1
            elif m == 2:
                norm, g, i = _norm(b, i, top, most)
                st[name] = (_table(norm, g), g)
            elif name not in st:
                raise ValueError("no table")
        r = _Back(b[i:])
        (tl, gl), (to, go), (tm, gm) = st["ll"], st["of"], st["ml"]
        sl, so, sm = r.take(gl), r.take(go), r.take(gm)
        rep, at, take = st["rep"], 0, r.take
        for j in range(n):
            cl, nl, bl = tl[sl]
            co, no, bo = to[so]
            cm, nm, bm = tm[sm]
            if co > 31:
                raise ValueError("broken distance")
            off = (1 << co) + take(co)
            base, x = _ML[cm]
            ml = base + take(x)
            base, x = _LL[cl]
            ll = base + take(x)
            if off > 3:
                off -= 3
                rep[:] = [off, rep[0], rep[1]]
            else:
                k = off - 1 + (ll == 0)
                off = rep[0] - 1 if k == 3 else rep[k]
                if k:
                    rep[:] = [off, rep[0], rep[1] if k != 1 else rep[2]]
            if j < n - 1:
                sl, sm, so = bl + take(nl), bm + take(nm), bo + take(no)
            out += lit[at:at + ll]
            at += ll
            s = len(out) - off
            if s < start or off < 1 or at > len(lit) or len(out) + ml > MAX:
                raise ValueError("broken distance")
            if off >= ml:
                out += out[s:s + ml]
            else:
                out += (bytes(out[s:]) * (ml // off + 1))[:ml]
        if r.p != 64:
            raise ValueError("broken stream")
        lit = lit[at:]
    out += lit


def zstd(b: bytes) -> bytes:
    """One Zstandard frame."""
    try:
        if b[:4] != b"\x28\xb5\x2f\xfd":
            raise ValueError("not Zstandard")
        d, i = b[4], 5
        single = d >> 5 & 1
        i += (0 if single else 1) + (0, 1, 2, 4)[d & 3] + ((1, 2, 4, 8)[d >> 6] if d >> 6 or single else 0)
        out, st = bytearray(), {"rep": [1, 4, 8]}
        while True:
            h = int.from_bytes(b[i:i + 3], "little")
            i, kind, n = i + 3, h >> 1 & 3, h >> 3
            if kind == 0:
                out += b[i:i + n]
                i += n
            elif kind == 1:
                out += b[i:i + 1] * min(n, MAX)
                i += 1
            elif kind == 2:
                if i + n > len(b):
                    raise ValueError("cut off")
                _block(b[i:i + n], out, st, 0)
                i += n
            else:
                raise ValueError("broken block")
            if len(out) > MAX:
                raise ValueError("too large")
            if h & 1:
                return bytes(out)
            if i >= len(b):
                raise ValueError("cut off")
    except IndexError:
        raise ValueError("broken data") from None


def blosc(b: bytes) -> bytes:
    """One Blosc 1 chunk that holds Zstandard blocks (or plain ones), bytes shuffled back in order."""
    if len(b) < 16:
        raise ValueError("cut off")
    flags, size = b[2], b[3]
    total, per, packed = (int.from_bytes(b[k:k + 4], "little") for k in (4, 8, 12))
    if packed != len(b) or total > MAX or not per or not size:
        raise ValueError("broken chunk")
    if flags & 2:
        return b[16:16 + total]
    if flags >> 5 != 4 or flags & 4 or not flags & 16 and size > 1 and per // size >= 128:
        raise ValueError("another packing")
    out = bytearray()
    for k in range(-(-total // per)):
        want = min(per, total - k * per)
        at = int.from_bytes(b[16 + 4 * k:20 + 4 * k], "little")
        n = int.from_bytes(b[at:at + 4], "little")
        d = b[at + 4:at + 4 + n]
        d = d if n == want else zstd(d)
        if len(d) != want:
            raise ValueError("broken chunk")
        if flags & 1 and size > 1:
            m = want // size
            x = bytearray(want)
            for j in range(size):
                x[j:m * size:size] = d[j * m:(j + 1) * m]
            x[m * size:] = d[m * size:]
            d = x
        out += d
    return bytes(out)
