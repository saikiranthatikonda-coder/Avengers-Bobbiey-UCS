"""SKY WINDOW: what is above you now, computed on this PC.

  Sun, Moon, planets   JPL's approximate elements (Mercury to Saturn), Meeus' short series (Sun), Schlyter's (Moon, with the parallax of your place). Checked against JPL Horizons
  stars                115 bright stars of the Hipparcos catalogue, turned from the year 2000 to today (precession)
  satellites           the orbit elements the GLOBAL MAP has fetched anyway (CelesTrak, or AMSAT), SGP4 here for the ISS and in the page for all of them
  aircraft             only what SURROUNDINGS RADAR or the GLOBAL MAP holds at that moment. Nothing is asked for: adsbgate.py stays the only door

It starts no request of its own. The place is the dashboard's (travel.dashboard_location), rounded to about a kilometre, and never leaves BUCS. The sky over a place tells
where the place is, so everything here is for the commander: at this PC, or on a phone with FULL CONTROL. Without a place there is no sky.
A pass of the ISS is "possible": it is lit and the sky is dark, but only a forecast knows about clouds (`Sky.clouds`), and without one that is "not known".

  GET /api/skywindow        the picture: tracks of the bodies, stars, lines, tonight
  GET /api/skywindow/air    aircraft that BUCS holds now
"""
from __future__ import annotations

import asyncio
import calendar
import inspect
import math
import re
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import nethttp
import plain
import rights

RAD = math.pi / 180
AU_KM, EARTH_KM = 149597870.7, 6378.137
STEP = 1800                                   # s between two points of a track; the page draws straight on between them
HORIZON = {"sun": -0.833, "moon": -0.833}     # height of the centre when the upper edge appears, with the usual refraction; -0.566 for points of light
sin, cos = (lambda d: math.sin(d * RAD)), (lambda d: math.cos(d * RAD))


# ═══ time and turning ═════════════════════════════════════════════════════════
def century(t: float) -> float:
    """Centuries of 36525 days since the noon of 1 January 2000, for the orbits: 69 s ahead of the clock (Terrestrial Time)."""
    return ((t + 69.2) / 86400 + 2440587.5 - 2451545.0) / 36525


def gmst(t: float) -> float:
    d = t / 86400 + 2440587.5 - 2451545.0
    return (280.46061837 + 360.98564736629 * d + 0.000387933 * (d / 36525) ** 2) % 360


def tilt(T: float) -> float:
    return 23.4392911 - 0.0130042 * T


def polar(x: float, y: float, z: float) -> tuple[float, float, float]:
    """→ right ascension (or longitude), declination (or latitude), distance"""
    r = math.sqrt(x * x + y * y + z * z)
    return math.degrees(math.atan2(y, x)) % 360, math.degrees(math.asin(max(-1.0, min(1.0, z / r)))), r


def vector(a: float, d: float, r: float = 1.0) -> tuple[float, float, float]:
    return r * cos(d) * cos(a), r * cos(d) * sin(a), r * sin(d)


def to_equator(lon: float, lat: float, eps: float) -> tuple[float, float]:
    x, y, z = vector(lon, lat)
    return polar(x, y * cos(eps) - z * sin(eps), y * sin(eps) + z * cos(eps))[:2]


def precess(ra: float, dec: float, T: float) -> tuple[float, float]:
    """A place among the stars of the year 2000 → the same in the coordinates of today (IAU 1976). In 27 years a star moves up to 0.4 degrees that way."""
    a = ((2306.2181 + (0.30188 + 0.017998 * T) * T) * T / 3600, (2306.2181 + (1.09468 + 0.018203 * T) * T) * T / 3600, (2004.3109 - (0.42665 + 0.041833 * T) * T) * T / 3600)
    x, y, z = cos(dec) * sin(ra + a[0]), cos(a[2]) * cos(dec) * cos(ra + a[0]) - sin(a[2]) * sin(dec), sin(a[2]) * cos(dec) * cos(ra + a[0]) + cos(a[2]) * sin(dec)
    return (math.degrees(math.atan2(x, y)) + a[1]) % 360, math.degrees(math.asin(max(-1.0, min(1.0, z))))


def altaz(ra: float, dec: float, lat: float, lon: float, t: float) -> tuple[float, float]:
    """→ height above the horizon, direction from north over east, in degrees, without refraction (static/skywindow.js does the same)"""
    h = gmst(t) + lon - ra
    up = sin(lat) * sin(dec) + cos(lat) * cos(dec) * cos(h)
    return math.degrees(math.asin(max(-1.0, min(1.0, up)))), math.degrees(math.atan2(-cos(dec) * sin(h), sin(dec) * cos(lat) - cos(dec) * cos(h) * sin(lat))) % 360


def apart(a: tuple, b: tuple) -> float:
    """Degrees between two places given as (longitude, latitude)."""
    p, q = vector(a[0], a[1]), vector(b[0], b[1])
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(p, q))))))


# ═══ Sun, Moon, planets ═══════════════════════════════════════════════════════
# JPL, "Approximate Positions of the Planets", table 1 (1800 to 2050): a, e, I, L, longitude of perihelion, node, each with its change in a century. ssd.jpl.nasa.gov/planets/approx_pos.html
_ELEMENTS = {
    "mercury": ((0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593), (0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081)),
    "venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255), (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0), (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891), (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909), (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448), (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
}
PLANETS = ("mercury", "venus", "mars", "jupiter", "saturn")
BODIES = ("sun", "moon", *PLANETS)
NAMES = {"sun": "the Sun", "moon": "the Moon", **{p: p.capitalize() for p in PLANETS}}


def orbit(p: str, T: float) -> tuple[float, float, float]:
    """Around the Sun, in the ecliptic of 2000, in AU."""
    a, e, i, L, w, n = (x + r * T for x, r in zip(*_ELEMENTS[p]))
    m = (L - w + 180) % 360 - 180
    E = m + math.degrees(e) * sin(m)
    for _ in range(8):
        step = (m - (E - math.degrees(e) * sin(E))) / (1 - e * cos(E))
        E += step
        if abs(step) < 1e-7:
            break
    x, y, w = a * (cos(E) - e), a * math.sqrt(1 - e * e) * sin(E), w - n
    return ((cos(w) * cos(n) - sin(w) * sin(n) * cos(i)) * x + (-sin(w) * cos(n) - cos(w) * sin(n) * cos(i)) * y,
            (cos(w) * sin(n) + sin(w) * cos(n) * cos(i)) * x + (-sin(w) * sin(n) + cos(w) * cos(n) * cos(i)) * y, sin(w) * sin(i) * x + cos(w) * sin(i) * y)


def sun(T: float) -> tuple[float, float]:
    """Longitude in the ecliptic of today, distance in AU (Meeus, Astronomical Algorithms, chapter 25)."""
    m = 357.52911 + (35999.05029 - 0.0001537 * T) * T
    c = (1.914602 - (0.004817 + 0.000014 * T) * T) * sin(m) + (0.019993 - 0.000101 * T) * sin(2 * m) + 0.000289 * sin(3 * m)
    e = 0.016708634 - (0.000042037 + 0.0000001267 * T) * T
    return (280.46646 + (36000.76983 + 0.0003032 * T) * T + c - 0.00569 - 0.00478 * sin(125.04 - 1934.136 * T)) % 360, 1.000001018 * (1 - e * e) / (1 + e * cos(m + c))


def moon(T: float) -> tuple[float, float, float]:
    """Longitude and latitude in the ecliptic of today, distance in Earth radii, seen from the Earth's centre (Schlyter, "How to compute planetary positions")."""
    d = T * 36525 + 1.5
    N, w, M = 125.1228 - 0.0529538083 * d, 318.0634 + 0.1643573223 * d, 115.3654 + 13.0649929509 * d
    Ms, Ls = 356.0470 + 0.9856002585 * d, 282.9404 + 4.70935e-5 * d + 356.0470 + 0.9856002585 * d
    e, E = 0.054900, M
    for _ in range(6):
        E -= (E - math.degrees(e) * sin(E) - M) / (1 - e * cos(E))
    v, _, r = polar(60.2666 * (cos(E) - e), 60.2666 * math.sqrt(1 - e * e) * sin(E), 0)
    lon, lat, r = polar(r * (cos(N) * cos(v + w) - sin(N) * sin(v + w) * cos(5.1454)), r * (sin(N) * cos(v + w) + cos(N) * sin(v + w) * cos(5.1454)), r * sin(v + w) * sin(5.1454))
    D, F = N + w + M - Ls, w + M
    lon += (-1.274 * sin(M - 2 * D) + 0.658 * sin(2 * D) - 0.186 * sin(Ms) - 0.059 * sin(2 * M - 2 * D) - 0.057 * sin(M - 2 * D + Ms) + 0.053 * sin(M + 2 * D) + 0.046 * sin(2 * D - Ms)
            + 0.041 * sin(M - Ms) - 0.035 * sin(D) - 0.031 * sin(M + Ms) - 0.015 * sin(2 * F - 2 * D) + 0.011 * sin(M - 4 * D))
    lat += -0.173 * sin(F - 2 * D) - 0.055 * sin(M - F - 2 * D) - 0.046 * sin(M + F - 2 * D) + 0.033 * sin(F + 2 * D) + 0.017 * sin(2 * M + F)
    return lon % 360, lat, r - 0.58 * cos(M - 2 * D) - 0.46 * cos(2 * D)


def observer(lat: float, lon: float, t: float) -> tuple[float, float, float]:
    """Where you stand, from the Earth's centre, in the directions of the stars, in km (WGS84)."""
    c = 1 / math.sqrt(1 - 0.00669438 * sin(lat) ** 2)
    x, y, _ = vector(gmst(t) + lon, 0, EARTH_KM * c * cos(lat))
    return x, y, EARTH_KM * c * (1 - 0.00669438) * sin(lat)


def body(name: str, t: float, lat: float, lon: float) -> dict:
    """{"ra", "dec"} of today's equator as seen from your place, and what belongs to the look of it: mag, lit (percent), from the Sun (degrees)."""
    T = century(t)
    eps, (ls, rs) = tilt(T), sun(T)
    if name == "sun":
        ra, dec = to_equator(ls, 0, eps)
        return {"ra": ra, "dec": dec, "mag": -26.7, "lit": 100, "off": 0.0}
    if name == "moon":
        lo, la, r = moon(T)
        ra, dec = to_equator(lo, la, eps)
        x, y, z = (a - b for a, b in zip(vector(ra, dec, r * EARTH_KM), observer(lat, lon, t)))
        off = apart((lo, la), (ls, 0))
        turn = math.degrees(math.atan2(rs * AU_KM * sin(off), r * EARTH_KM - rs * AU_KM * cos(off)))      # the angle Sun, Moon, Earth
        ra, dec, _ = polar(x, y, z)
        return {"ra": ra, "dec": dec, "mag": -12.7 + 0.026 * abs(turn) + 4e-9 * turn ** 4, "lit": 50 * (1 + cos(turn)), "off": off, "age": (lo - ls) % 360}
    e = orbit("earth", T)
    p = orbit(name, T)
    far = math.dist(p, e)
    p = orbit(name, T - far * 499.005 / 86400 / 36525)      # the light left it that long ago
    x, y, z = (a - b for a, b in zip(p, e))
    far, r, s = math.sqrt(x * x + y * y + z * z), math.hypot(*p), math.hypot(*e)
    lo, la, _ = polar(x, y, z)
    ra, dec = precess(*to_equator(lo, la, tilt(0)), T)
    fv = math.degrees(math.acos(max(-1.0, min(1.0, (r * r + far * far - s * s) / (2 * r * far)))))
    m = 5 * math.log10(r * far)
    if name == "saturn":
        tip = math.degrees(math.asin(sin(la) * cos(28.06) - cos(la) * sin(28.06) * sin(lo - 169.51)))      # how far the rings are open
        m += -9.0 + 0.044 * fv - 2.6 * abs(sin(tip)) + 1.2 * sin(tip) ** 2
    else:
        m += {"mercury": -0.36 + 0.027 * fv + 2.2e-13 * fv ** 6, "venus": -4.34 + 0.013 * fv + 4.2e-7 * fv ** 3, "mars": -1.51 + 0.016 * fv, "jupiter": -9.25 + 0.014 * fv}[name]
    return {"ra": ra, "dec": dec, "mag": m, "lit": 50 * (1 + cos(fv)), "off": math.degrees(math.acos(max(-1.0, min(1.0, (s * s + far * far - r * r) / (2 * s * far)))))}


PHASES = ("new moon", "a waxing crescent", "the first quarter", "a waxing Moon, more than half", "full moon", "a waning Moon, more than half", "the last quarter", "a waning crescent")


def phase(age: float) -> str:
    """The four named moments last about a day; between them the Moon waxes or wanes."""
    for i, a in enumerate((0, 90, 180, 270, 360)):
        if abs(age - a) <= 6.5:
            return PHASES[i * 2 % 8]
    return PHASES[int(age // 90) * 2 + 1]


# ═══ stars ════════════════════════════════════════════════════════════════════
# Hipparcos number | Bayer name | name | right ascension | declination (degrees, year 2000) | brightness | colour (B-V). Every star down to magnitude 2.1, and those the lines need.
_STARS = """\
32349|alf CMa|Sirius|101.287|-16.716|-1.44|0.01
30438|alf Car|Canopus|95.988|-52.696|-0.62|0.16
69673|alf Boo|Arcturus|213.915|19.182|-0.05|1.24
71683|alf Cen A|Rigil Kentaurus|219.902|-60.834|-0.01|0.71
91262|alf Lyr|Vega|279.235|38.784|0.03|-0.00
24608|alf Aur|Capella|79.172|45.998|0.08|0.80
24436|bet Ori|Rigel|78.634|-8.202|0.18|-0.03
37279|alf CMi|Procyon|114.825|5.225|0.40|0.43
7588|alf Eri|Achernar|24.429|-57.237|0.45|-0.16
27989|alf Ori|Betelgeuse|88.793|7.407|0.45|1.50
68702|bet Cen|Hadar|210.956|-60.373|0.61|-0.23
97649|alf Aql|Altair|297.696|8.868|0.76|0.22
60718|alf01 Cru|Acrux|186.650|-63.099|0.77|-0.24
21421|alf Tau|Aldebaran|68.980|16.509|0.87|1.54
80763|alf Sco|Antares|247.352|-26.432|1.06|1.86
65474|alf Vir|Spica|201.298|-11.161|0.98|-0.23
37826|bet Gem|Pollux|116.329|28.026|1.16|0.99
113368|alf PsA|Fomalhaut|344.413|-29.622|1.17|0.14
102098|alf Cyg|Deneb|310.358|45.280|1.25|0.09
62434|bet Cru|Mimosa|191.930|-59.689|1.25|-0.24
49669|alf Leo|Regulus|152.093|11.967|1.36|-0.09
33579|eps CMa|Adhara|104.656|-28.972|1.50|-0.21
36850|alf Gem|Castor|113.650|31.888|1.58|0.03
61084|gam Cru|Gacrux|187.791|-57.113|1.59|1.60
85927|lam Sco|Shaula|263.402|-37.104|1.62|-0.23
25336|gam Ori|Bellatrix|81.283|6.350|1.64|-0.22
25428|bet Tau|Elnath|81.573|28.608|1.65|-0.13
45238|bet Car|Miaplacidus|138.300|-69.717|1.67|0.07
26311|eps Ori|Alnilam|84.053|-1.202|1.69|-0.18
26727|zet Ori|Alnitak|85.190|-1.943|1.74|-0.20
109268|alf Gru|Alnair|332.058|-46.961|1.73|-0.07
62956|eps UMa|Alioth|193.507|55.960|1.76|-0.02
54061|alf UMa|Dubhe|165.932|61.751|1.81|1.06
15863|alf Per|Mirfak|51.081|49.861|1.79|0.48
34444|del CMa|Wezen|107.098|-26.393|1.83|0.67
90185|eps Sgr|Kaus Australis|276.043|-34.385|1.79|-0.03
67301|eta UMa|Alkaid|206.885|49.313|1.85|-0.10
28360|bet Aur|Menkalinan|89.882|44.947|1.90|0.08
31681|gam Gem|Alhena|99.428|16.399|1.93|0.00
30324|bet CMa|Mirzam|95.675|-17.956|1.98|-0.24
46390|alf Hya|Alphard|141.897|-8.659|1.99|1.44
11767|alf UMi|Polaris|37.955|89.264|1.97|0.64
9884|alf Ari|Hamal|31.793|23.462|2.01|1.15
3419|bet Cet|Diphda|10.897|-17.987|2.04|1.02
92855|sig Sgr|Nunki|283.816|-26.297|2.05|-0.13
5447|bet And|Mirach|17.433|35.621|2.07|1.58
677|alf And|Alpheratz|2.097|29.090|2.07|-0.04
27366|kap Ori|Saiph|86.939|-9.670|2.07|-0.17
72607|bet UMi|Kochab|222.676|74.156|2.07|1.47
86032|alf Oph|Rasalhague|263.734|12.560|2.08|0.15
14576|bet Per|Algol|47.042|40.956|2.09|-0.00
9640|gam01 And|Almach|30.975|42.330|2.10|1.37
57632|bet Leo|Denebola|177.265|14.572|2.14|0.09
25930|del Ori|Mintaka|83.002|-0.299|2.25|-0.17
76267|alf CrB|Alphecca|233.672|26.715|2.22|0.03
100453|gam Cyg|Sadr|305.557|40.257|2.23|0.67
3179|alf Cas|Schedar|10.127|56.537|2.24|1.17
87833|gam Dra|Eltanin|269.152|51.489|2.24|1.52
746|bet Cas|Caph|2.295|59.150|2.28|0.38
65378|zet UMa|Mizar|200.981|54.925|2.23|0.06
82396|eps Sco|Larawag|252.541|-34.293|2.29|1.14
78401|del Sco|Dschubba|240.083|-22.622|2.29|-0.12
53910|bet UMa|Merak|165.460|56.383|2.34|0.03
107315|eps Peg|Enif|326.046|9.875|2.38|1.52
113881|bet Peg|Scheat|345.944|28.083|2.44|1.66
58001|gam UMa|Phecda|178.458|53.695|2.41|0.04
113963|alf Peg|Markab|346.190|15.205|2.49|-0.00
4427|gam Cas|Navi|14.177|60.717|2.15|-0.05
102488|eps Cyg|Aljanah|311.553|33.970|2.48|1.02
1067|gam Peg|Algenib|3.309|15.184|2.83|-0.19
6686|del Cas|Ruchbah|21.454|60.235|2.66|0.16
8886|eps Cas|Segin|28.599|63.670|3.35|-0.15
59774|del UMa|Megrez|183.857|57.033|3.32|0.08
97165|del Cyg|Fawaris|296.244|45.131|2.86|-0.00
95947|bet01 Cyg|Albireo|292.680|27.960|3.05|1.09
50583|gam Leo|Algieba|154.993|19.842|2.01|1.13
47908|eps Leo|Epsilon Leonis|146.463|23.774|2.97|0.81
49583|eta Leo|Eta Leonis|151.833|16.763|3.48|-0.03
50335|zet Leo|Adhafera|154.173|23.417|3.43|0.31
54872|del Leo|Zosma|168.527|20.524|2.56|0.13
54879|tet Leo|Chertan|168.560|15.430|3.33|-0.00
86228|tet Sco|Sargas|264.330|-42.998|1.86|0.41
78820|bet01 Sco|Acrab|241.359|-19.805|2.56|-0.07
78265|pi. Sco|Pi Scorpii|239.713|-26.114|2.89|-0.18
81266|tau Sco|Tau Scorpii|248.971|-28.216|2.82|-0.21
86670|kap Sco|Kappa Scorpii|265.622|-39.030|2.39|-0.17
84143|eta Sco|Eta Scorpii|258.038|-43.239|3.32|0.44
59747|del Cru|Imai|183.786|-58.749|2.79|-0.19
35904|eta CMa|Aludra|111.024|-29.303|2.45|-0.08
97278|gam Aql|Tarazed|296.565|10.613|2.72|1.51
98036|bet Aql|Alshain|298.828|6.407|3.71|0.85
28380|tet Aur|Mahasim|89.930|37.213|2.65|-0.08
23015|iot Aur|Hassaleh|74.248|33.166|2.69|1.49
92420|bet Lyr|Sheliak|282.520|33.363|3.52|0.00
93194|gam Lyr|Sulafat|284.736|32.690|3.25|-0.05
72105|eps Boo|Izar|221.247|27.074|2.35|0.97
67927|eta Boo|Muphrid|208.671|18.398|2.68|0.58
17702|eta Tau|Alcyone|56.871|24.105|2.85|-0.09
26451|zet Tau|Tianguan|84.411|21.143|2.97|-0.15
20889|eps Tau|Ain|67.154|19.180|3.53|1.01
20205|gam Tau|Prima Hyadum|64.948|15.628|3.65|0.98
75097|gam UMi|Pherkad|230.182|71.834|3.00|0.06
32246|eps Gem|Mebsuta|100.983|25.131|3.06|1.38
30343|mu. Gem|Tejat|95.740|22.514|2.87|1.62
93506|zet Sgr|Ascella|285.653|-29.880|2.60|0.06
89931|del Sgr|Kaus Media|275.249|-29.828|2.72|1.38
88635|gam02 Sgr|Alnasl|271.452|-30.424|2.98|0.98
90496|lam Sgr|Kaus Borealis|276.993|-25.421|2.82|1.02
39953|gam02 Vel|Regor|122.383|-47.337|1.75|-0.14
41037|eps Car|Avior|125.628|-59.510|1.86|1.20
82273|alf TrA|Atria|252.166|-69.028|1.91|1.45
42913|del Vel|Alsephina|131.176|-54.709|1.93|0.04
100751|alf Pav|Peacock|306.412|-56.735|1.94|-0.12
68933|tet Cen|Menkent|211.671|-36.370|2.06|1.01
112122|bet Gru|Tiaki|340.667|-46.885|2.07|1.61"""
STARS = {b: {"id": b, "name": n, "ra": float(ra), "dec": float(dec), "mag": float(m), "bv": float(bv), "hip": int(h)} for h, b, n, ra, dec, m, bv in (x.split("|") for x in _STARS.splitlines())}
# constellation: its name, other names people say, the lines
LINES: dict[str, tuple[str, str, str]] = {
    "ori": ("Orion", "the hunter", "alf Ori-gam Ori,alf Ori-zet Ori,gam Ori-del Ori,del Ori-eps Ori,eps Ori-zet Ori,zet Ori-kap Ori,del Ori-bet Ori,kap Ori-bet Ori"),
    "uma": ("the Big Dipper", "the plough|big dipper|plough|ursa major|the great bear|great bear|saptarishi", "alf UMa-bet UMa,bet UMa-gam UMa,gam UMa-del UMa,del UMa-alf UMa,del UMa-eps UMa,eps UMa-zet UMa,zet UMa-eta UMa"),
    "cas": ("Cassiopeia", "", "bet Cas-alf Cas,alf Cas-gam Cas,gam Cas-del Cas,del Cas-eps Cas"),
    "cyg": ("the Swan", "swan|cygnus|the northern cross|northern cross", "alf Cyg-gam Cyg,gam Cyg-bet01 Cyg,eps Cyg-gam Cyg,gam Cyg-del Cyg"),
    "lyr": ("the Lyre", "lyre|lyra", "alf Lyr-bet Lyr,bet Lyr-gam Lyr,gam Lyr-alf Lyr"),
    "aql": ("the Eagle", "eagle|aquila", "gam Aql-alf Aql,alf Aql-bet Aql"),
    "leo": ("the Lion", "lion|leo", "alf Leo-eta Leo,eta Leo-gam Leo,gam Leo-zet Leo,zet Leo-eps Leo,gam Leo-del Leo,del Leo-bet Leo,bet Leo-tet Leo,tet Leo-del Leo,tet Leo-alf Leo"),
    "sco": ("the Scorpion", "scorpion|scorpius|scorpio", "bet01 Sco-del Sco,pi. Sco-del Sco,del Sco-alf Sco,alf Sco-tau Sco,tau Sco-eps Sco,eps Sco-eta Sco,eta Sco-tet Sco,tet Sco-kap Sco,kap Sco-lam Sco"),
    "sgr": ("the Teapot", "teapot|sagittarius|the archer", "gam02 Sgr-del Sgr,gam02 Sgr-eps Sgr,eps Sgr-del Sgr,del Sgr-lam Sgr,lam Sgr-sig Sgr,sig Sgr-zet Sgr,zet Sgr-eps Sgr"),
    "cru": ("the Southern Cross", "southern cross|crux", "alf01 Cru-gam Cru,bet Cru-del Cru"),
    "cma": ("the Great Dog", "great dog|canis major", "alf CMa-bet CMa,alf CMa-del CMa,del CMa-eps CMa,del CMa-eta CMa"),
    "gem": ("the Twins", "twins|gemini", "alf Gem-bet Gem,alf Gem-eps Gem,eps Gem-mu. Gem,bet Gem-gam Gem"),
    "tau": ("the Bull", "bull|taurus", "gam Tau-alf Tau,alf Tau-zet Tau,gam Tau-eps Tau,eps Tau-bet Tau"),
    "aur": ("the Charioteer", "charioteer|auriga", "alf Aur-bet Aur,bet Aur-tet Aur,tet Aur-bet Tau,bet Tau-iot Aur,iot Aur-alf Aur"),
    "boo": ("the Herdsman", "herdsman|bootes|boötes", "alf Boo-eps Boo,alf Boo-eta Boo"),
    "peg": ("Pegasus", "the great square|the square of pegasus", "alf Peg-bet Peg,bet Peg-alf And,alf And-gam Peg,gam Peg-alf Peg,alf Peg-eps Peg"),
    "and": ("Andromeda", "", "alf And-bet And,bet And-gam01 And"),
}
HINTS = {
    "alf CMa": "It is the brightest star of the night. The three stars of Orion's belt point down to it.", "alf Tau": "It is reddish. Orion's belt points up to it.", "alf Ori": "It is the reddish shoulder of Orion.",
    "bet Ori": "It is the bluish foot of Orion.", "alf Boo": "It is orange. Follow the curve of the Big Dipper's handle away from the bowl.", "alf Vir": "Follow the curve of the Big Dipper's handle to Arcturus, and on.",
    "alf UMi": "The two outer stars of the Big Dipper's bowl point to it. It stays in the same place all night.", "alf Lyr": "It is the brightest corner of the big triangle Vega, Deneb, Altair.", "alf Cyg": "It is one corner of the big triangle Vega, Deneb, Altair.",
    "alf Aql": "It is one corner of the big triangle Vega, Deneb, Altair, with a fainter star close on each side.", "alf Sco": "It is the reddish heart of the Scorpion.", "alf Leo": "It is the dot below the Lion's mane, which looks like a question mark in a mirror.",
    "alf PsA": "It stands alone in an empty part of the sky.", "alf Gem": "Castor and Pollux stand close together. Castor is the fainter one.", "bet Gem": "Castor and Pollux stand close together. Pollux is the brighter one.",
    "alf01 Cru": "It is the foot of the Southern Cross.", "alf Cen A": "Together with Hadar it points to the Southern Cross.", "bet Cen": "Together with Rigil Kentaurus it points to the Southern Cross.",
    "venus": "It is the brightest point of light after the Moon.", "jupiter": "It is brighter than every star and shines steadily.", "mars": "It is reddish and hardly twinkles.", "saturn": "It is pale yellow and hardly twinkles.",
    "mercury": "It is low in the twilight and hard to find.", "moon": "", "sun": "Never look at the Sun, and never point binoculars at it.",
    "ori": "Look for three stars in a short straight row: the belt.", "uma": "Look for seven stars in the shape of a pan with a bent handle.", "cas": "Look for five stars in the shape of a W.", "cru": "Look for four stars in the shape of a small kite.",
    "tau": "Look for a small V of stars, with reddish Aldebaran at one of its tips.", "gem": "Castor and Pollux, two bright stars close together, are the heads of the twins.", "leo": "Look for a question mark in a mirror. Regulus is its dot.",
    "sco": "Look for a long hook of stars with reddish Antares near its upper end.", "cyg": "Look for a large cross. Deneb is its top.", "sgr": "Look for a group of stars in the shape of a teapot.", "peg": "Look for a large square of four stars.",
    "boo": "Orange Arcturus is its brightest star.", "aur": "Look for a ring of five stars. Capella is the brightest.", "cma": "Sirius, the brightest star of the night, is its heart.", "lyr": "Look for bright Vega with a small group of stars beside it.",
    "aql": "Look for bright Altair with a fainter star close on each side.", "and": "Look for a bowed line of three stars that begins at a corner of the square of Pegasus.",
}


# ═══ satellites: SGP4 ═════════════════════════════════════════════════════════
class Orbit:
    """One satellite from its two published lines. The near part of SGP4 (Vallado, Crawford, Hujsak and Kelso 2006, WGS72): orbits of less than 225 minutes, so also the ISS.
    tests/test_skywindow.py holds it against satellite.js, which the page uses."""
    KE, J2, J3, J4, R = 0.07436691613317342, 0.001082616, -0.00000253881, -0.00000165597, 6378.135

    def __init__(self, l1: str, l2: str):
        exp = lambda x: float(f"{x[0]}.{x[1:6].strip() or 0}e{x[6:8]}") if x.strip() else 0.0      # noqa: E731  " 12345-3" is 0.12345e-3
        self.id, year, day = l1[2:7].strip(), int(l1[18:20]), float(l1[20:32])
        self.epoch = calendar.timegm((2000 + year if year < 57 else 1900 + year, 1, 1, 0, 0, 0)) + (day - 1) * 86400
        self.bstar, i, self.node, self.e, self.arg, self.M = exp(l1[53:61]), float(l2[8:16]) * RAD, float(l2[17:25]) * RAD, float("0." + l2[26:33].strip()), float(l2[34:42]) * RAD, float(l2[43:51]) * RAD
        n0 = float(l2[52:63]) * 2 * math.pi / 1440
        if not 0 < n0 or 2 * math.pi / n0 >= 225:
            raise ValueError("a far orbit")
        e, B, j2 = self.e, self.bstar, self.J2
        self.i, c, s = i, math.cos(i), math.sin(i)
        self.c, self.s, c2, om = c, s, c * c, 1 - e * e
        ak = (self.KE / n0) ** (2 / 3)
        d1 = 0.75 * j2 * (3 * c2 - 1) / (math.sqrt(om) * om)
        d = d1 / ak ** 2
        d = d1 / (ak * (1 - d * d - d * (1 / 3 + 134 * d * d / 81))) ** 2
        n = self.n = n0 / (1 + d)
        a = self.a = (self.KE / n) ** (2 / 3)
        p, self.con41, con42 = a * om, 3 * c2 - 1, 1 - 5 * c2
        low = (a * (1 - e) - 1) * self.R
        near = 20 if low < 98 else low - 78 if low < 156 else 78
        q, S = ((120 - near) / self.R) ** 4, near / self.R + 1
        x = 1 / (a - S)
        eta = self.eta = a * e * x
        ee, et, psi = e * eta, eta * eta, abs(1 - eta * eta)
        k = q * x ** 4
        k1 = k / psi ** 3.5
        C2 = k1 * n * (a * (1 + 1.5 * et + ee * (4 + et)) + 0.375 * j2 * x / psi * self.con41 * (8 + 3 * et * (8 + et)))
        C1 = self.C1 = B * C2
        C3 = -2 * k * x * self.J3 / j2 * n * s / e if e > 1e-4 else 0.0
        self.x1 = 1 - c2
        self.C4 = 2 * n * k1 * a * om * (eta * (2 + 0.5 * et) + e * (0.5 + 2 * et) - j2 * x / (a * psi) * (-3 * self.con41 * (1 - 2 * ee + et * (1.5 - 0.5 * ee)) + 0.75 * self.x1 * (2 * et - ee * (1 + et)) * math.cos(2 * self.arg)))
        self.C5 = 2 * k1 * a * om * (1 + 2.75 * (et + ee) + ee * et)
        t1, c4 = 1.5 * j2 / (p * p) * n, c2 * c2
        t2, t3 = 0.5 * t1 * j2 / (p * p), -0.46875 * self.J4 / p ** 4 * n
        self.dM = n + 0.5 * t1 * math.sqrt(om) * self.con41 + 0.0625 * t2 * math.sqrt(om) * (13 - 78 * c2 + 137 * c4)
        self.darg = -0.5 * t1 * con42 + 0.0625 * t2 * (7 - 114 * c2 + 395 * c4) + t3 * (3 - 36 * c2 + 49 * c4)
        self.dnode = -t1 * c + (0.5 * t2 * (4 - 19 * c2) + 2 * t3 * (3 - 7 * c2)) * c
        self.om_, self.xm_ = B * C3 * math.cos(self.arg), -2 / 3 * k * B / ee if e > 1e-4 else 0.0
        self.nodecf, self.t2_ = -3.5 * om * t1 * c * C1, 1.5 * C1
        self.xl_, self.ay_ = -0.25 * self.J3 / j2 * s * (3 + 5 * c) / (1 + c if abs(1 + c) > 1.5e-12 else 1.5e-12), -0.5 * self.J3 / j2 * s
        self.dmo, self.x7 = (1 + eta * math.cos(self.M)) ** 3, 7 * c2 - 1
        self.simple = low < 220
        C11 = C1 * C1
        self.D2 = 4 * a * x * C11
        w = self.D2 * x * C1 / 3
        self.D3, self.D4 = (17 * a + S) * w, 0.5 * w * a * x * (221 * a + 31 * S) * C1
        self.t3_, self.t4_ = self.D2 + 2 * C11, 0.25 * (3 * self.D3 + C1 * (12 * self.D2 + 10 * C11))
        self.t5_ = 0.2 * (3 * self.D4 + 12 * C1 * self.D3 + 6 * self.D2 ** 2 + 15 * C11 * (2 * self.D2 + C11))

    def at(self, t: float) -> tuple[float, float, float] | None:
        """km from the Earth's centre, in the directions of the stars (TEME). None: it has come down."""
        m = (t - self.epoch) / 60
        M, arg = self.M + self.dM * m, self.arg + self.darg * m
        node, ta, te, tl = self.node + self.dnode * m + self.nodecf * m * m, 1 - self.C1 * m, self.bstar * self.C4 * m, self.t2_ * m * m
        if not self.simple:
            w = self.om_ * m + self.xm_ * ((1 + self.eta * math.cos(M)) ** 3 - self.dmo)
            M, arg = M + w, arg - w
            ta -= self.D2 * m ** 2 + self.D3 * m ** 3 + self.D4 * m ** 4
            te += self.bstar * self.C5 * (math.sin(M) - math.sin(self.M))
            tl += self.t3_ * m ** 3 + m ** 4 * (self.t4_ + m * self.t5_)
        a, e = self.a * ta * ta, max(1e-6, self.e - te)
        if e >= 1 or a < 0.95:
            return None
        M += self.n * tl
        ax, w = e * math.cos(arg), 1 / (a * (1 - e * e))
        ay = e * math.sin(arg) + w * self.ay_
        u = (M + arg + w * self.xl_ * ax) % (2 * math.pi)
        E = u
        for _ in range(10):
            step = max(-0.95, min(0.95, (u - ay * math.cos(E) + ax * math.sin(E) - E) / (1 - math.cos(E) * ax - math.sin(E) * ay)))
            E += step
            if abs(step) < 1e-12:
                break
        c, s = math.cos(E), math.sin(E)
        el2 = ax * ax + ay * ay
        p = a * (1 - el2)
        if p < 0:
            return None
        r, b, w = a * (1 - ax * c - ay * s), math.sqrt(1 - el2), (ax * s - ay * c) / (1 + math.sqrt(1 - el2))
        su, cu = a / r * (s - ay - ax * w), a / r * (c - ax + ay * w)
        s2, c2 = 2 * cu * su, 1 - 2 * su * su
        t1 = 0.5 * self.J2 / p
        t2 = t1 / p
        r = r * (1 - 1.5 * t2 * b * self.con41) + 0.5 * t1 * self.x1 * c2
        if r < 1:
            return None
        u, node, i = math.atan2(su, cu) - 0.25 * t2 * self.x7 * s2, node + 1.5 * t2 * self.c * s2, self.i + 1.5 * t2 * self.c * self.s * c2
        k = r * self.R
        return (k * (math.cos(node) * math.cos(u) - math.sin(node) * math.sin(u) * math.cos(i)), k * (math.sin(node) * math.cos(u) + math.cos(node) * math.sin(u) * math.cos(i)), k * math.sin(u) * math.sin(i))

    def look(self, t: float, lat: float, lon: float) -> dict | None:
        """{"el", "az", "km", "lit"}: height, direction, distance, and whether the Sun shines on it."""
        p = self.at(t)
        if p is None:
            return None
        ra, dec, far = polar(*(a - b for a, b in zip(p, observer(lat, lon, t))))
        el, az = altaz(ra, dec, lat, lon, t)
        return {"el": el, "az": az, "km": far, "lit": sunlit(p, t)}


def sunlit(p: tuple, t: float) -> bool:
    """Is this point outside the shadow of the Earth?"""
    T = century(t)
    s = vector(*to_equator(sun(T)[0], 0, tilt(T)))
    along = sum(a * b for a, b in zip(p, s))
    return along > 0 or math.sqrt(max(0.0, sum(a * a for a in p) - along * along)) > EARTH_KM


def passes(sat: Orbit, lat: float, lon: float, t0: float, t1: float, most: int = 3) -> list[dict]:
    """When it can be seen: 10 degrees above the horizon, in the Sun's light, while the Sun is 6 degrees below yours."""
    def seen(t):
        q = body("sun", t, lat, lon)
        if altaz(q["ra"], q["dec"], lat, lon, t)[0] > -6:
            return None
        x = sat.look(t, lat, lon)
        return x if x and x["el"] >= 10 and x["lit"] else None

    def edge(a, b, on):                                   # the second at which it begins (on=True: seen at b) or ends
        while b - a > 1:
            m = (a + b) / 2
            a, b = (a, m) if bool(seen(m)) == on else (m, b)
        return b if on else a
    out, t, was = [], t0, False
    while t < t1 and len(out) < most:
        now = seen(t)
        if now and not was:
            a = t if t == t0 else edge(t - 30, t, True)
            b = t
            while seen(b + 30):
                b += 30
            b = edge(b, b + 30, False)
            path = [(x, sat.look(x, lat, lon)) for x in [a + (b - a) * i / 40 for i in range(41)]]
            top = max(path, key=lambda x: x[1]["el"])
            after = sat.look(b + 5, lat, lon)
            if b - a >= 20:
                out.append({"from": a, "to": b, "top": top[0], "el": round(top[1]["el"]), "az": [round(x["az"]) for x in (path[0][1], top[1], path[-1][1])], "ends": round(path[-1][1]["el"]), "km": round(top[1]["km"]),
                            "shadow": bool(after and not after["lit"] and after["el"] > 10)})
            t, was = b + 60, False
            continue
        was = bool(now)
        t += 30
    return out


# ═══ rising, setting, the night ═══════════════════════════════════════════════
def height(name: str, t: float, lat: float, lon: float) -> float:
    b = STARS[name] if name in STARS else body(name, t, lat, lon)
    return altaz(*(precess(b["ra"], b["dec"], century(t)) if name in STARS else (b["ra"], b["dec"])), lat, lon, t)[0]


def crossings(name: str, t0: float, t1: float, lat: float, lon: float, h: float | None = None) -> list[tuple[float, str]]:
    """[(time, "rise" | "set")] between two moments."""
    h = HORIZON.get(name, -0.566) if h is None else h
    out, t, a = [], t0, height(name, t0, lat, lon) - h
    while t < t1:
        n = min(t1, t + 600)
        b = height(name, n, lat, lon) - h
        if (a > 0) != (b > 0):
            x, y = t, n
            while y - x > 1:
                m = (x + y) / 2
                x, y = (m, y) if (height(name, m, lat, lon) - h > 0) == (a > 0) else (x, m)
            out.append((y, "rise" if b > 0 else "set"))
        t, a = n, b
    return out


def night(t: float, lat: float, lon: float) -> dict:
    """The night it is, or the next one: {"kind": "night", "from", "to"}. Far in the north and south: "light" (the Sun does not set) or "dark" (it does not rise) for the next 24 hours."""
    c, up = crossings("sun", t - 26 * 3600, t + 50 * 3600, lat, lon), height("sun", t, lat, lon) > HORIZON["sun"]
    a = next((x for x, k in c if k == "set" and x > t), None) if up else next((x for x, k in reversed(c) if k == "set" and x <= t), None)
    b = next((x for x, k in c if k == "rise" and x > (a or t)), None)
    if a and b and b - a < 26 * 3600 and a - t < 26 * 3600:
        return {"kind": "night", "from": a, "to": b}
    return {"kind": "light" if up else "dark", "from": t, "to": t + 86400}


# ═══ words ════════════════════════════════════════════════════════════════════
DIRS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
FISTS = ("", "one fist", "two fists", "three fists", "four fists", "five fists", "six fists", "seven fists", "eight fists")


def way(az: float) -> str:
    return DIRS[int((az + 22.5) % 360 // 45)]


def spot(el: float, az: float) -> str:
    if el >= 75:
        return "almost straight above you"
    return f"{'low ' if el < 15 else 'high ' if el >= 50 else ''}in the {way(az)}, about {max(1, round(el))} {'degree' if round(el) <= 1 else 'degrees'} up"


def find(el: float, az: float) -> str:
    """How to find it without an instrument. Never said about the Sun."""
    if el >= 75:
        return "Look almost straight up."
    if el < 5:
        return f"Face {way(az)}. It is just above the horizon, so you need a free view."
    return f"Face {way(az)} and look {FISTS[max(1, min(8, round(el / 10)))]} above the horizon. A fist at arm's length covers about 10 degrees."


def clock(t: float, now: float) -> str:
    a, b = time.localtime(t), time.localtime(now)
    days = round((time.mktime((*a[:3], 12, 0, 0, 0, 0, -1)) - time.mktime((*b[:3], 12, 0, 0, 0, 0, -1))) / 86400)
    return time.strftime("at %H:%M", a) if days == 0 else time.strftime("tomorrow at %H:%M", a) if days == 1 else time.strftime("on %A at %H:%M", a)


def zone(t: float) -> int:
    """How many seconds this PC's clock is ahead of UTC at that moment."""
    return calendar.timegm(time.localtime(t)) - calendar.timegm(time.gmtime(t))


def elsewhere(lon: float, t: float) -> bool:
    """Is the place so far east or west of this PC's time zone that its clocks must show another hour?"""
    return abs((lon * 240 - zone(t) + 43200) % 86400 - 43200) > 3.5 * 3600


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def listed(xs: list[str]) -> str:
    return " and ".join([", ".join(xs[:-1]), xs[-1]] if len(xs) > 1 else xs)


# ═══ tonight ══════════════════════════════════════════════════════════════════
def tonight(now: float, lat: float, lon: float, n: dict, iss: list[dict]) -> list[dict]:
    """What is worth a look from now to sunrise, in the order of the clock. Each: {"id", "title", "text", "from", "to", "best", "el", "az", "kind"}"""
    if n["kind"] == "light":
        return []
    out, ts = [], [t for t in range(-int(-max(now, n["from"]) // 600) * 600, int(n["to"]) + 1, 600)]
    if len(ts) < 2:
        return []
    look = {k: [(lambda b, t: (*altaz(b["ra"], b["dec"], lat, lon, t), b))(body(k, t, lat, lon), t) for t in ts] for k in BODIES}
    dark = [x[0] for x in look["sun"]]

    def window(k, least, deep):
        """The longest time in one piece in which it stands high enough in a dark enough sky."""
        runs, run = [], []
        for i, x in enumerate(look[k]):
            if x[0] >= least and dark[i] <= deep:
                run.append(i)
            elif run:
                runs.append(run)
                run = []
        runs += [run] if run else []
        return max(runs, key=len) if runs and len(max(runs, key=len)) > 1 else None

    hm = lambda t: time.strftime("%H:%M", time.localtime(t))      # noqa: E731  within one night the hour is enough

    def add(k, w, title, text, kind="planet", **kw):
        best = max(w, key=lambda i: look[k][i][0])
        el, az = look[k][best][:2]
        dawn = ts[w[-1]] >= n["to"] - 5400 and w[-1] < len(ts) - 1 and look[k][w[-1] + 1][0] > 8
        when = f"{'from now' if ts[w[0]] <= now + 600 else 'from ' + hm(ts[w[0]])} until {'sunrise' if w[-1] == len(ts) - 1 else 'dawn' if dawn else hm(ts[w[-1]])}"
        when = f"{when}{f', best around {hm(ts[best])}' if len(w) > 6 else ''}, {spot(el, az)}."
        out.append({"id": k, "title": title, "text": f"{text} You can see it {when}", "short": cap(when), "from": ts[w[0]], "to": ts[w[-1]], "best": ts[best], "el": round(el), "az": round(az), "kind": kind, **kw})

    m = look["moon"][len(ts) // 2][2]
    w = window("moon", 5, 0)
    if w and m["lit"] > 1.5:
        add("moon", w, "The Moon", f"It is {phase(m['age'])}, {round(m['lit'])} percent lit." + (" Its light hides the faint stars." if m["lit"] > 60 else ""), "moon")
    for k in PLANETS:
        b = look[k][len(ts) // 2][2]
        deep = -3 if b["mag"] < -3 else -6 if b["mag"] < 0.8 else -9
        w = window(k, 5 if k == "mercury" else 8, deep) if b["mag"] < 2.2 else None
        if w:
            add(k, w, NAMES[k], HINTS[k], mag=round(b["mag"], 1))
    for p in iss:
        if p["from"] < n["to"]:
            out.append({"id": "iss", "title": "The space station ISS", "text": pass_text(p, now), "short": f"A possible pass {clock(p['from'], now)}, highest at {hm(p['top'])}, {spot(p['el'], p['az'][1])}.", "from": p["from"], "to": p["to"], "best": p["top"], "el": p["el"], "az": p["az"][1], "kind": "iss"})
    # two of them close together, at the moment they stand highest while it is dark
    pairs = [(a, b) for i, a in enumerate(("moon", *PLANETS)) for b in ("moon", *PLANETS)[i + 1:]]
    for a, b in pairs:
        both = [i for i in range(len(ts)) if min(look[a][i][0], look[b][i][0]) > 8 and dark[i] < -6]
        if not both:
            continue
        i = max(both, key=lambda i: look[a][i][0])
        gap = apart(look[a][i][1::-1], look[b][i][1::-1])
        if gap < (6 if a == "moon" else 3) and look[b][i][2]["mag"] < 2.2:
            out.append({"id": b, "title": f"{cap(NAMES[a])} beside {NAMES[b]}", "text": f"They stand only {plain.many(max(1, round(gap)), 'degree')} apart around {hm(ts[i])}, {spot(*look[a][i][:2])}.",
                        "from": ts[both[0]], "to": ts[both[-1]], "best": ts[i], "el": round(look[a][i][0]), "az": round(look[a][i][1]), "kind": "pair"})
    # the picture of stars that stands best, once in the evening and once after midnight
    had = set()
    for part in (0.3, 0.75):
        i = min(range(len(ts)), key=lambda i: abs(ts[i] - (n["from"] + part * (n["to"] - n["from"]))))
        if dark[i] > -12 or abs(ts[i] - (n["from"] + part * (n["to"] - n["from"]))) > 3600:
            continue
        T, best = century(ts[i]), None
        for k, (name, _, pairs_) in LINES.items():
            xs = [altaz(*precess(STARS[s]["ra"], STARS[s]["dec"], T), lat, lon, ts[i]) for s in sorted(set(re.split("[-,]", pairs_)))]
            low, shine = min(x[0] for x in xs), min(STARS[s]["mag"] for s in set(re.split("[-,]", pairs_)))
            worth = min(low, 40) - 9 * shine                       # high enough is enough; then the brighter one
            if low > 25 and k not in had and (best is None or worth > best[0]):
                mid = polar(*[sum(vector(x[1], x[0])[j] for x in xs) for j in range(3)])
                best = (worth, k, name, mid[1], mid[0])
        if best:
            had.add(best[1])
            out.append({"id": best[1], "title": cap(best[2]), "text": f"{HINTS.get(best[1], '')} Around {hm(ts[i])} it stands {spot(best[3], best[4])}.".strip(), "from": ts[i] - 3600, "to": ts[i] + 3600, "best": ts[i], "el": round(best[3]), "az": round(best[4]), "kind": "stars"})
    return sorted(out, key=lambda x: x["best"])


def pass_text(p: dict, now: float) -> str:
    mins = max(1, round((p["to"] - p["from"]) / 60))
    return (f"A possible pass {clock(p['from'], now)}, for about {plain.many(mins, 'minute')}: it comes up in the {way(p['az'][0])}, stands highest at {time.strftime('%H:%M', time.localtime(p['top']))}, {spot(p['el'], p['az'][1])}, "
            f"and {'fades into the shadow of the Earth' if p['shadow'] else 'goes down'} in the {way(p['az'][2])}. It looks like a bright star that moves steadily and does not blink.")


# ═══ the engine ═══════════════════════════════════════════════════════════════
MINE = "The sky over your place would tell where you are, so BUCS shows it only to the commander at this PC, or on a phone with FULL CONTROL."
NO_PLACE = "BUCS knows no place for your sky yet. Set one with LOCATION on the weather card, or in TRAVEL MODE."
NO_CLOUDS = "Clouds are not known: BUCS has no forecast for them here."


class Sky:
    def __init__(self, state: dict | None = None, now=time.time):
        self.state, self.now = state if state is not None else {}, now
        self._kept: tuple | None = None
        self._run: tuple | None = None

    def place(self) -> dict | None:
        """The dashboard's place, to about a kilometre. The built-in example city is no place of yours."""
        try:
            import travel
            p = travel.dashboard_location(self.state)
            return {"lat": round(float(p["lat"]), 2), "lon": round(float(p["lon"]), 2), "name": p.get("name") or "your place", "basis": travel.basis(p.get("source"))} if p else None
        except Exception:
            return None

    # ── what other sections hold; nothing is fetched here ──
    def sats(self) -> dict:
        """The orbit elements of the GLOBAL MAP. Looking at them keeps its own timetable going (one fetch in six hours)."""
        g = self.state.get("globalmap")
        if g is None:
            return {"list": [], "why": "The GLOBAL MAP, which has the orbits, is not running."}
        try:
            g.touch("satellites")
            g.kick()
        except RuntimeError:                              # asked from a thread without a loop: its own timer looks after it
            pass
        d = g.layer("satellites")
        return {"list": d.get("sats") or [], "from": (d.get("source") or {}).get("last_ok"), "provider": (d.get("meta") or {}).get("provider") or "CelesTrak",
                "why": "" if d.get("sats") else "The orbits are being fetched. Ask again in a minute." if d.get("status") in ("pending", None) else "CelesTrak and AMSAT give no answer now, so satellites are not known."}

    async def sats_soon(self, wait: float = 5.0) -> dict:
        d = self.sats()
        while not d["list"] and d["why"].startswith("The orbits are") and wait > 0:
            await asyncio.sleep(0.25)
            wait, d = wait - 0.25, self.sats()
        return d

    def air(self, place: dict) -> dict:
        """Aircraft with a height, 5 degrees above the horizon or more, whose last position is under two minutes old."""
        import radar
        now, rows, known = self.now(), {}, False
        for (la, lo, _nm), hit in list((getattr(self.state.get("radar"), "air", None) or {}).items()):
            if "payload" in hit and now - hit["t"] < 120 and radar.hav_km(place["lat"], place["lon"], la, lo) < 60:
                known = True
                for a in radar.parse_aircraft(hit["payload"], place["lat"], place["lon"], 150, hit["t"]):
                    rows[str(a["id"]).lower()] = {"id": a["id"], "name": a["label"], "type": a["type"] or "", "lat": a["lat"], "lon": a["lon"], "ft": a["alt_ft"], "kt": a["gs_kt"], "track": a["track"], "t": a["fix_t"] or hit["t"], "from": "adsb.lol"}
        c = (getattr(self.state.get("globalmap"), "cache", None) or {}).get("opensky") or {}
        if c.get("last_ok") and now - c["last_ok"] < 120:
            known = True
            for icao, call, _land, lon, lat, alt, vel, trk, _v, t, *_ in c.get("extra", {}).get("rows") or []:
                if str(icao).lower() not in rows and abs(lat - place["lat"]) < 1.5 and alt and t:
                    rows[str(icao).lower()] = {"id": icao, "name": call or icao, "type": "", "lat": lat, "lon": lon, "ft": round(alt / 0.3048), "kt": round(vel / 0.514444) if vel is not None else None, "track": trk, "t": t, "from": "OpenSky"}
        out = []
        for a in rows.values():
            if not isinstance(a["ft"], (int, float)) or a["ft"] < 300 or now - a["t"] > 120:
                continue
            km = radar.hav_km(place["lat"], place["lon"], a["lat"], a["lon"])
            a["el"], a["az"], a["km"] = round(math.degrees(math.atan2(a["ft"] * 0.0003048 - km * km / 12742, max(km, 0.01))), 1), round(radar.bearing(place["lat"], place["lon"], a["lat"], a["lon"]), 1), round(km, 1)
            if a["el"] >= 5:
                out.append(a)
        return {"known": known, "rows": sorted(out, key=lambda a: -a["el"])[:80], "generated": now,
                "say": "" if known else "BUCS holds no fresh positions of aircraft now. They come while SURROUNDINGS RADAR or the flights of the GLOBAL MAP are open."}

    async def clouds(self, lat: float, lon: float, t: float) -> float | None:
        """Percent of the sky covered at that hour, or None: not known. BUCS's own weather service answers it as soon as it can (`clouds(lat, lon, t)`)."""
        ask = getattr(self.state.get("weather"), "clouds", None)
        if not callable(ask):
            return None
        try:
            v = ask(lat, lon, t)
            v = await asyncio.wait_for(v, 4) if inspect.isawaitable(v) else v
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100 else None
        except Exception:
            return None

    # ── the picture ──
    def _compute(self, place: dict, sats: dict, now: float) -> dict:
        lat, lon, T = place["lat"], place["lon"], century(now)
        n = night(now, lat, lon)
        iss, row = {"known": False, "say": sats["why"] or "The ISS is not in the list of orbits now.", "passes": []}, next((s for s in sats["list"] if str(s.get("id")) == "25544"), None)
        if row:
            try:
                sat = Orbit(row["l1"], row["l2"])
                old = max(0.0, (now - sat.epoch) / 86400)
                iss = {"known": True, "say": "", "passes": passes(sat, lat, lon, now, now + 5 * 86400) if old < 14 else [], "days": round(old, 1), "at": sat.look(now, lat, lon)}
                if iss["passes"]:
                    iss["next"] = pass_text(iss["passes"][0], now)
                if old >= 14:
                    iss["say"] = "The orbit of the ISS that BUCS holds is more than two weeks old, too old for a pass."
                elif old > 3:
                    iss["say"] = f"The orbit is {round(old)} days old, so a pass can come some minutes earlier or later."
            except (ValueError, IndexError, KeyError):
                pass
        t0, tracks = min(now, n["from"]) - STEP, []
        ts = [t0 + i * STEP for i in range(int((max(now + 25 * 3600, n["to"]) - t0) // STEP) + 2)]
        for k in BODIES:
            b, xs = body(k, now, lat, lon), [body(k, t, lat, lon) for t in ts]
            tracks.append({"id": k, "name": cap(NAMES[k]), "kind": k if k in ("sun", "moon") else "planet", "mag": round(b["mag"], 1), "lit": round(b["lit"], 1), "hint": HINTS[k], "h0": HORIZON.get(k, -0.566),
                           **({"phase": phase(b["age"])} if k == "moon" else {}), "track": [[round(x["ra"], 3), round(x["dec"], 3)] for x in xs]})
        order = {b: i for i, b in enumerate(STARS)}
        say = {k: v[0] for k, v in LINES.items()}
        return {"night": n, "t0": t0, "step": STEP, "bodies": tracks, "iss": iss, "tonight": tonight(now, lat, lon, n, iss["passes"]),
                "stars": [[b, s["name"], *(round(x, 3) for x in precess(s["ra"], s["dec"], T)), s["mag"], s["bv"], say.get(b[-3:].lower(), "")] for b, s in STARS.items()],
                "lines": [{"id": k, "name": cap(v[0]), "hint": HINTS.get(k, ""), "pairs": [[order[x] for x in p.split("-")] for p in v[2].split(",")]} for k, v in LINES.items()], "hints": {b: HINTS[b] for b in STARS if b in HINTS}}

    async def picture(self, wait: float = 5.0) -> dict | None:
        """Everything for the dashboard's place, a minute at a time. None: no place is known."""
        place = self.place()
        if place is None:
            return None
        sats, now = await self.sats_soon(wait), self.now()
        key = (place["lat"], place["lon"], sats.get("from"), len(sats["list"]))
        if self._kept and self._kept[0] == key and now - self._kept[1] < 60:
            pic = self._kept[2]
        else:
            if self._run is None or self._run[0] != key or self._run[1].done():
                self._run = (key, asyncio.ensure_future(asyncio.to_thread(self._compute, place, sats, now)))
            pic = await asyncio.shield(self._run[1])
            seen = [await self.clouds(place["lat"], place["lon"], x["best"]) for x in pic["tonight"]]
            pic["tonight"] = [{**x, "clouds": None if c is None else round(c)} for x, c in zip(pic["tonight"], seen)]
            c = await self.clouds(place["lat"], place["lon"], now)
            pic["clouds"] = {"now": None if c is None else round(c), "say": "" if c is not None or any(x is not None for x in seen) else NO_CLOUDS}
            self._kept = (key, now, pic)
        return {"now": now, "place": place, "sats": {k: v for k, v in sats.items() if k != "list"} | {"n": len(sats["list"])}, **pic}

    # ── answers in words ──
    def _look(self, name: str, p: dict) -> tuple[float, float]:
        s, lat, lon = STARS.get(name), p["place"]["lat"], p["place"]["lon"]
        if name in LINES:
            xs = [altaz(*precess(STARS[b]["ra"], STARS[b]["dec"], century(p["now"])), lat, lon, p["now"]) for b in set(re.split("[-,]", LINES[name][2]))]
            _az, el, _ = polar(*[sum(vector(x[1], x[0])[j] for x in xs) for j in range(3)])
            return el, _az
        ra, dec = precess(s["ra"], s["dec"], century(p["now"])) if s else (lambda b: (b["ra"], b["dec"]))(body(name, p["now"], lat, lon))
        return altaz(ra, dec, lat, lon, p["now"])

    def _dark(self, p: dict) -> float:
        return self._look("sun", p)[0]

    def _cloudy(self, c, then: str = "") -> str:
        return " Clouds are not known." if c is None else f" About {round(c)} percent of the sky {'is' if not then else 'may be'} covered by clouds{then}."

    def say_up(self, p: dict) -> str:
        """"What is above me?" """
        up, h = {k: x for k in (*BODIES, *STARS) if (x := self._look(k, p))[0] > 3}, self._dark(p)
        out = []
        if h > -3:
            out.append(f"The Sun is {spot(*up['sun'])}." if "sun" in up else "The Sun has just set." if p["night"]["from"] <= p["now"] else "The Sun is at the horizon.")
            if "moon" in up:
                out.append(f"The Moon is up too, {spot(*up['moon'])}.")
            ps = [NAMES[k] for k in PLANETS if k in up]
            if ps:
                out.append(f"{listed(ps)} {'is' if len(ps) == 1 else 'are'} above you as well, but the sky is too bright for {'it' if len(ps) == 1 else 'them'}.")
        else:
            big = [f"{NAMES[k]} {spot(*up[k])}" for k in ("moon", *PLANETS) if k in up and up[k][0] > 5]
            stars = sorted((k for k in up if k in STARS and up[k][0] > 12), key=lambda k: STARS[k]["mag"])[:3 if h < -6 else 1]
            if big:
                out.append(f"Above you now: {'; '.join(big)}.")
            if stars:
                out.append(f"The brightest {'star is' if len(stars) == 1 else 'stars are'} {listed([STARS[k]['name'] + ' in the ' + way(up[k][1]) if up[k][0] < 75 else STARS[k]['name'] + ' almost straight above you' for k in stars])}.")
        a = p["iss"].get("at")
        if a and a["el"] > 10:
            out.append(f"The space station ISS is passing right now, {spot(a['el'], a['az'])}{'.' if a['lit'] and h < -6 else ', but it cannot be seen: ' + ('the sky is too bright.' if h >= -6 else 'it is in the shadow of the Earth.')}")
        air = self.air(p["place"])
        if air["rows"]:
            x = air["rows"][0]
            out.append(f"BUCS holds {plain.many(len(air['rows']), 'aircraft', 'aircraft')} in your sky. The highest is {x['name']}, {spot(x['el'], x['az'])}.")
        return " ".join(out or ["No bright body is above your horizon now."]) + self._cloudy(p["clouds"]["now"])

    def say_where(self, p: dict, name: str) -> str:
        if name == "iss":
            return self.say_iss(p, True)
        who = STARS[name]["name"] if name in STARS else LINES[name][0] if name in LINES else NAMES[name]
        (el, az), h, now = self._look(name, p), self._dark(p), p["now"]
        if el > 0:
            bright = name in ("sun", "moon") or h < (-3 if name in ("venus", "jupiter") else -6)
            c = next((t for t, k in crossings(name, now, now + 86400, p["place"]["lat"], p["place"]["lon"]) if k == "set"), None) if name not in LINES else None
            return (f"{cap(who)} is {spot(el, az)}. " + (HINTS["sun"] if name == "sun" else f"{find(el, az)} {HINTS.get(name, '')}".strip() if bright else "You cannot see it now, because the sky is too bright.")
                    + (f" It sets {clock(c, now)}." if c else "") + ("" if name == "sun" or not bright else self._cloudy(p["clouds"]["now"])))
        return f"{cap(who)} is below your horizon now. " + (f"Its brightest star is {STARS[min(set(re.split('[-,]', LINES[name][2])), key=lambda b: STARS[b]['mag'])]['name']}. " if name in LINES else "") + self.say_when(p, name, True)

    def say_when(self, p: dict, name: str, short: bool = False) -> str:
        """When it can be seen next, or rises."""
        if name == "iss":
            return self.say_iss(p)
        who = STARS[name]["name"] if name in STARS else LINES[name][0] if name in LINES else NAMES[name]
        lat, lon, now = p["place"]["lat"], p["place"]["lon"], p["now"]
        t = next((x for x in p["tonight"] if x["id"] == name and x["kind"] != "pair"), None)
        if t and not short:
            return f"{t['title']}: {t['text']}{self._cloudy(t['clouds'], ' then')}"
        if name in LINES:
            name = min(set(re.split("[-,]", LINES[name][2])), key=lambda b: STARS[b]["mag"])
        c = crossings(name, now, now + 25 * 3600, lat, lon)
        up, down = next((x for x, k in c if k == "rise"), None), next((x for x, k in c if k == "set"), None)
        if not c:
            return f"It does not {'set' if self._look(name, p)[0] > 0 else 'rise'} at your place in the next day."
        s = (f"It rises {clock(up, now)}" if short else f"{cap(who)} rises {clock(up, now)}") if up else ""
        s = f"{s} and sets {clock(down, now)}." if s and down else f"{s or cap(who)}{'.' if s else ' sets ' + clock(down, now) + '.'}"
        off = body(name, now, lat, lon)["off"] if name in PLANETS else 99
        return s + (f" It stands too close to the Sun to be seen these days, only {round(off)} degrees away." if off < 12 else "")

    def say_edge(self, p: dict, name: str, what: str) -> str:
        """"When does the Moon rise?" """
        who, now = STARS[name]["name"] if name in STARS else NAMES[name], p["now"]
        t = next((t for t, k in crossings(name, now, now + 26 * 3600, p["place"]["lat"], p["place"]["lon"]) if k == what), None)
        az = altaz(*(lambda b: (b["ra"], b["dec"]))(body(name, t, p["place"]["lat"], p["place"]["lon"])), p["place"]["lat"], p["place"]["lon"], t)[1] if t and name in BODIES else None
        return f"{cap(who)} {what}s {clock(t, now)}{f', in the {way(az)}' if az is not None else ''}." if t else f"{cap(who)} does not {what} at your place in the next day."

    def say_iss(self, p: dict, here: bool = False) -> str:
        i, now, out = p["iss"], p["now"], []
        if not i["known"]:
            return i["say"]
        a = i.get("at")
        if here and a:
            out.append(f"The ISS is {spot(a['el'], a['az'])}, {round(a['km'], -1):,.0f} kilometres from you." if a["el"] > 0 else "The ISS is below your horizon now.")
        n = i["passes"][0] if i["passes"] else None
        if n:
            c = next((x["clouds"] for x in p["tonight"] if x["kind"] == "iss" and x["from"] == n["from"]), None)
            out.append(pass_text(n, now) + self._cloudy(c, " then"))
        elif not i["say"].startswith("The orbit of"):
            out.append("In the next five days it does not come by while your sky is dark and the Sun still shines on it.")
        return " ".join(out + ([i["say"]] if i["say"] else []))

    def say_tonight(self, p: dict) -> str:
        n, now, xs = p["night"], p["now"], p["tonight"]
        if n["kind"] == "light":
            return "The Sun does not set at your place in the next 24 hours, so there is no dark sky."
        head = f"The Sun sets {clock(n['from'], now)}. " if n["from"] > now else ""
        if not xs:
            return head + "Nothing bright is left to see before the Sun comes up." if not head else head + "No planet, no pass of the ISS and no Moon stands well tonight."
        order = {"iss": 0, "pair": 1, "moon": 2, "planet": 3, "stars": 4}
        top = sorted(sorted(xs, key=lambda x: (order[x["kind"]], x.get("mag", 0)))[:6], key=lambda x: x["best"])
        c = [x["clouds"] for x in top if x["clouds"] is not None]
        return head + " ".join(f"{x['title']}: {x.get('short') or x['text']}" for x in top) + (f" About {round(sum(c) / len(c))} percent of the sky may be covered by clouds." if c else " Clouds are not known.")

    def say_planets(self, p: dict) -> str:
        xs = [x for x in p["tonight"] if x["kind"] == "planet"]
        return " ".join(f"{x['title']}: {x['short']}" for x in xs) + " Clouds are not known." * all(x["clouds"] is None for x in xs) if xs else "No planet stands in a dark sky before the next sunrise."

    def say_moon(self, p: dict) -> str:
        b = body("moon", p["now"], p["place"]["lat"], p["place"]["lon"])
        full = ((180 - b["age"]) % 360) / 12.1908
        when = "It is full about now." if full < 0.6 or full > 29 else f"The next full moon is in about {plain.many(round(full), 'day')}."
        name = phase(b["age"])
        return f"The Moon is {'at ' if 'quarter' in name else ''}{name}, {round(b['lit'])} percent lit. {when}"

    async def facts(self, q: str = "") -> dict:
        """For the agents (dashboard_context): no coordinates, no name of the place."""
        p = await self.picture(1.5)
        if p is None:
            return {}
        n = p["night"]
        up = [{"name": cap(NAMES[k]), "where": spot(*x)} for k in BODIES if (x := self._look(k, p))[0] > 0]
        return {"summary": self.say_up(p), "moon": self.say_moon(p), "next_iss_pass": self.say_iss(p), **({"dark_from": time.strftime("%H:%M", time.localtime(n["from"])), "dark_until": time.strftime("%H:%M", time.localtime(n["to"]))} if n["kind"] == "night" else {}),
                "above_the_horizon": up, "worth_a_look": [{"title": x["title"], "text": x["text"], "at": time.strftime("%H:%M", time.localtime(x["best"]))} for x in p["tonight"]], "note": p["clouds"]["say"]}


def of(state: dict) -> Sky:
    if "skywindow" not in state:
        state["skywindow"] = Sky(state)
    return state["skywindow"]


# ═══ spoken orders ════════════════════════════════════════════════════════════
_LEAD = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+|please |can you |could you |tell me )+", re.I)
_ISS = r"(?:iss|(?:international )?space station)"
WHO = {"iss": "iss", "space station": "iss", "international space station": "iss", **{k: k for k in BODIES}, **{s["name"].lower(): b for b, s in STARS.items()}, "north star": "alf UMi", "pole star": "alf UMi", "dog star": "alf CMa",
       **{re.sub("^the ", "", v[0]).lower(): k for k, v in LINES.items()}, **{re.sub("^the ", "", x): k for k, v in LINES.items() for x in v[1].split("|") if x}}
_NAMES = "|".join(re.escape(x) for x in sorted(WHO, key=len, reverse=True))
_WHEN = r"(?: (?:in the (?:night )?sky|right now|now|tonight|today|at the moment|from here|next|again|over (?:me|us|here)))*"
_ASKS = [
    ("up", re.compile(rf"^what(?:'s| is| are| can i see| do i see)(?: up| flying)? (?:above|over) (?:me|us|my (?:head|house|place))(?: in the sky)?{_WHEN}$", re.I)),
    ("tonight", re.compile(r"^what(?:'s| is| can (?:i|we) see| will (?:i|we) see| could i see| should i look at)?(?: there)?(?: to see| up| visible| worth seeing)? in (?:the|my|tonight's) (?:night )?sky(?: tonight| this evening| after dark)?$|^what(?:'s| is) worth (?:seeing|a look) in (?:the|my) sky(?: tonight)?$"
                           r"|^(?:the |my |give me the |show me the )?(?:night )?sky (?:report|tonight)$|^(?:what (?:stars|constellations)|which (?:stars|constellations)) (?:can i see|are (?:visible|up))(?: tonight| now| right now)?$", re.I)),
    ("planets", re.compile(r"^(?:what|which|are any|any) planets? (?:can (?:i|we) see|are (?:up|visible|out|in the sky)|is (?:up|visible)|visible|up)(?: in the sky)?(?: tonight| now| right now)?$", re.I)),
    ("moon", re.compile(r"^(?:what(?:'s| is) the (?:moon phase|phase of the moon|moon's phase)|(?:what|which) phase is the moon(?: in)?|how full is the moon|when is the (?:next )?full moon|is (?:it|there) (?:a )?full moon)(?: tonight| today| now| right now)?$", re.I)),
    ("where", re.compile(rf"^where(?:'s| is| are| can i (?:see|find)| do i find) (?:the )?(?:planet |star |constellation )?(?P<who>{_NAMES}){_WHEN}$", re.I)),
    ("edge", re.compile(rf"^(?:when|what time) (?:does|will|is) (?:the )?(?P<who>{'|'.join(x for x in WHO if WHO[x] in BODIES and x != 'sun')}) (?P<edge>rise|set|come up|go down)(?: tonight| today| tomorrow)?$", re.I)),
    ("edge", re.compile(r"^(?:when|what time) is (?:the )?(?:next )?(?P<edge>moonrise|moonset)(?: tonight| today| tomorrow)?$", re.I)),
    ("when", re.compile(rf"^when (?:can|could|will) (?:i|we) (?:next )?(?:see|spot|watch) (?:the )?(?:planet |star |constellation )?(?P<who>{_NAMES}){_WHEN}$", re.I)),
    ("iss", re.compile(rf"^(?:when (?:does|will|is) (?:the )?(?:next )?{_ISS} (?:next )?(?:pass|fly|come|be visible|visible|go)(?: by| over| overhead| past| here| me| us| my (?:house|place|city|head))*{_WHEN}|(?:when is )?(?:the |any )?(?:next )?(?:visible )?{_ISS} (?:pass|passes|flyover)(?: over me)?{_WHEN}|can i see (?:the )?{_ISS}{_WHEN})$", re.I)),
]


def understand(text: str) -> tuple[str, str, str] | None:
    """(what is asked, about whom, "rise" or "set"), only when the whole sentence is understood."""
    s = _LEAD.sub("", re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip(" .!?"))
    for k, rx in _ASKS:
        if m := rx.match(s):
            g = m.groupdict()
            e = (g.get("edge") or "").lower()
            return k, WHO.get((g.get("who") or "moon").lower(), "moon"), "set" if e in ("set", "go down", "moonset") else "rise" if e else ""
    return None


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """"what is above me", "where is Jupiter", "when can I see the ISS", "what's in the sky tonight". Reads only; the answer tells where the operator is, so it is his own."""
    m = understand(text)
    if m is None:
        return None
    if not rights.own(ctx):
        return rights.refused(ctx, MINE)
    k, who, edge = m

    async def read(_p=None):
        e = of(ctx)
        p = await e.picture(15.0 if k == "iss" else 5.0)                # just after a start the orbits are still on their way
        if p is None:
            return NO_PLACE
        said = {"up": lambda: e.say_up(p), "tonight": lambda: e.say_tonight(p), "planets": lambda: e.say_planets(p), "moon": lambda: e.say_moon(p), "where": lambda: e.say_where(p, who), "when": lambda: e.say_when(p, who),
                "edge": lambda: e.say_edge(p, who, edge), "iss": lambda: e.say_iss(p)}[k]()
        return said + (f" These are the hours of this PC's clock, not of {p['place']['name']}." if elsewhere(p["place"]["lon"], p["now"]) and re.search(r"\d\d:\d\d", said) else "")
    return {"say": None, "slow": True, "run": read, "agent": "hawkeye", "ui": [{"type": "dash-cmd", "target": "skywindow"}], "action": {"name": "sky.report"}, "intent": "skywindow", "private": rights.OWN}


# ═══ routes ═══════════════════════════════════════════════════════════════════
def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    of(st)

    def mine() -> bool:
        return bool(ctx["commander"]()) and rights.own(st)

    @r.get("/api/skywindow")
    async def picture():
        if not mine():
            return {"ok": True, "mine": False, "say": MINE}
        p = await of(st).picture(1.0)
        return nethttp.quick_json({"ok": True, "mine": True, "place": None, "say": NO_PLACE} if p is None else {"ok": True, "mine": True, "elsewhere": elsewhere(p["place"]["lon"], p["now"]), **p})

    @r.get("/api/skywindow/air")
    async def air():
        if not mine():
            return JSONResponse({"ok": False, "error": MINE}, status_code=403)
        e = of(st)
        p = e.place()
        return nethttp.quick_json({"ok": True, **e.air(p)}) if p else {"ok": True, "known": False, "rows": [], "say": NO_PLACE}
    return r
