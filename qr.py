"""QR · a small QR code writer (bytes, level M, up to 213 letters) so a phone can scan the dashboard's address. No dependency.

ISO/IEC 18004 by the book: data → blocks with Reed-Solomon codes → the snake through the matrix → the mask with the least penalty.
Read back by an independent reader (OpenCV) in the tests that run on GitHub."""
from __future__ import annotations

# version: (error words per block, [(blocks, data words each), …]) for level M; where the alignment squares stand
_V = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]), 6: (16, [(4, 27)]),
      7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]), 10: (26, [(4, 43), (1, 44)])}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x = (_x << 1) ^ (0x11D if _x & 128 else 0)
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]
_MASK = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
         lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)


def reed_solomon(data: list[int], n: int) -> list[int]:
    gen = [1]
    for i in range(n):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _EXP[_LOG[g] + i] if g else 0
        gen = nxt
    rest = list(data) + [0] * n
    for i in range(len(data)):
        k = rest[i]
        if k:
            for j, g in enumerate(gen):
                rest[i + j] ^= _EXP[_LOG[g] + _LOG[k]] if g else 0
    return rest[-n:]


def _bch(v: int, poly: int, bits: int) -> int:
    r = v << bits
    while r.bit_length() > bits:
        r ^= poly << (r.bit_length() - poly.bit_length())
    return v << bits | r


def _words(text: str) -> tuple[int, list[int]]:
    raw = text.encode("utf-8")
    for v, (ec, groups) in _V.items():
        room, wide = sum(n * k for n, k in groups), 16 if v >= 10 else 8
        if 4 + wide + 8 * len(raw) <= room * 8:
            break
    else:
        raise ValueError("too long for this QR writer")
    bits = "0100" + format(len(raw), f"0{wide}b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    blocks, at = [], 0
    for n, k in groups:
        for _ in range(n):
            blocks.append(data[at:at + k])
            at += k
    codes = [reed_solomon(b, ec) for b in blocks]
    return v, [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)] + [c[i] for i in range(ec) for c in codes]


def matrix(text: str) -> list[list[int]]:
    """Rows of 0 and 1 (1 = dark), without the white border."""
    v, words = _words(text)
    n = 17 + 4 * v
    base: list[list[int | None]] = [[None] * n for _ in range(n)]

    def put(r, c, d):
        if 0 <= r < n and 0 <= c < n:
            base[r][c] = int(d)
    for y, x in ((3, 3), (3, n - 4), (n - 4, 3)):                       # the three big corner squares with their white edge
        for r in range(-4, 5):
            for c in range(-4, 5):
                put(y + r, x + c, max(abs(r), abs(c)) not in (2, 4))
    for y in _ALIGN[v]:
        for x in _ALIGN[v]:
            if base[y][x] is None:
                for r in range(-2, 3):
                    for c in range(-2, 3):
                        put(y + r, x + c, max(abs(r), abs(c)) != 1)
    for i in range(8, n - 8):                                           # the timing lines
        base[6][i] = base[i][6] = (i + 1) % 2
    put(n - 8, 8, 1)
    if v >= 7:
        info = _bch(v, 0x1F25, 12)
        for i in range(18):
            put(i // 3, n - 11 + i % 3, info >> i & 1)
            put(n - 11 + i % 3, i // 3, info >> i & 1)
    spots = [[(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)],
             [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]]
    for s in spots:
        for r, c in s:
            put(r, c, 0)
    path, up, c = [], True, n - 1
    while c > 0:
        c -= c == 6
        for r in (range(n - 1, -1, -1) if up else range(n)):
            path += [(r, k) for k in (c, c - 1) if base[r][k] is None]
        up, c = not up, c - 2
    bits = [w >> (7 - i) & 1 for w in words for i in range(8)]
    bits += [0] * (len(path) - len(bits))
    best = None
    for k, mask in enumerate(_MASK):
        m = [list(row) for row in base]
        for (r, c), b in zip(path, bits):
            m[r][c] = b ^ (mask(r, c) == 0)
        fmt = _bch(k, 0x537, 10) ^ 0x5412                               # level M is 00, so only the mask's number counts
        for s in spots:
            for i, (r, c) in enumerate(s):
                m[r][c] = fmt >> (14 - i) & 1
        m[n - 8][8] = 1
        p = _penalty(m)
        if best is None or p < best[0]:
            best = (p, m)
    return best[1]


def _penalty(m) -> int:
    n, p = len(m), 0
    for rows in (m, list(zip(*m))):
        for row in rows:
            s = "".join(map(str, row))
            run = 1
            for a, b in zip(s, s[1:] + "x"):
                if a == b:
                    run += 1
                else:
                    p, run = p + (run - 2 if run >= 5 else 0), 1
            p += 40 * sum(s[i:i + 11] in ("10111010000", "00001011101") for i in range(n - 10))
    p += 3 * sum(m[r][c] == m[r + 1][c] == m[r][c + 1] == m[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    return p + 10 * int(abs(sum(map(sum, m)) * 100 / n / n - 50) // 5)


def svg(text: str) -> str:
    """The code as a picture with its white border, black on white so every phone can read it."""
    m = matrix(text)
    n = len(m) + 8
    d = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(m) for c, x in enumerate(row) if x)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" role="img" aria-label="QR code of the address"><path fill="#fff" d="M0 0h{n}v{n}H0z"/><path d="{d}"/></svg>'
