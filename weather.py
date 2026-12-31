"""Weather now and for seven days, for one place: a measurement and two official models (skydata.py). Free, no key. Defaults to Hyderabad."""

import asyncio
import time

import skydata


WMO_LABELS = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers", 81: "Heavy showers", 82: "Violent showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Storm w/ hail", 99: "Severe storm",
}

WMO_GLYPH = {
    0: "☀", 1: "🌤", 2: "⛅", 3: "☁",
    45: "🌫", 48: "🌫",
    51: "🌦", 53: "🌦", 55: "🌧",
    61: "🌧", 63: "🌧", 65: "🌧",
    66: "🌧", 67: "🌧",
    71: "🌨", 73: "🌨", 75: "❄",
    77: "❄",
    80: "🌦", 81: "🌧", 82: "🌧",
    85: "🌨", 86: "❄",
    95: "⛈", 96: "⛈", 99: "⛈",
}
NIGHT_GLYPH = {0: "🌙", 1: "🌙", 2: "☁", 51: "🌧", 53: "🌧", 80: "🌧"}       # v10.1: no sun in the picture after sunset


DAILY = {"code": "weather_code", "high_c": "temperature_2m_max", "low_c": "temperature_2m_min", "rain_pct": "precipitation_probability_max", "rain_mm": "precipitation_sum",
         "uv": "uv_index_max", "sunrise": "sunrise", "sunset": "sunset", "wind_kmh": "wind_speed_10m_max"}


def days(payload: dict) -> list[dict]:
    """The next seven days, today first (v10.1). Sunrise and sunset are the place's own clock time."""
    d = (payload or {}).get("daily") or {}
    out = []
    for i, day in enumerate(d.get("time") or []):
        row = {k: (d.get(f) or [])[i] if i < len(d.get(f) or []) else None for k, f in DAILY.items()}
        code = row.pop("code")
        out.append({"date": day, "day": time.strftime("%A", time.strptime(day, "%Y-%m-%d")), "label": WMO_LABELS.get(code, "—") if code is not None else None,
                    **row, "sunrise": (row["sunrise"] or "")[-5:] or None, "sunset": (row["sunset"] or "")[-5:] or None})
    return out


class WeatherService:
    """Accepts ad-hoc lat/lon at call time so the dashboard
    can re-fetch when the user's geolocation is detected. Each coord pair has
    its own short-lived cache."""

    def __init__(self, lat: float | None = None, lon: float | None = None,
                 city: str = "Hyderabad", hub=None) -> None:
        self.chosen = lat is not None and lon is not None      # the built-in city is only an example, never "where you are"
        self.lat, self.lon = (lat, lon) if self.chosen else (17.385, 78.4867)
        self.city, self.hub = city, hub
        self._cache: dict[str, tuple[dict, float]] = {}
        self._inflight: dict[str, asyncio.Future] = {}
        self._stale: dict[str, tuple[dict, float]] = {}
        self.last_ok = 0.0
        self._sky: tuple | None = None

    async def clouds(self, lat: float, lon: float, t: float) -> float | None:
        """Percent of the sky covered in the hour around t, at most a week ahead, or None: not known. An estimate from the model's light (skydata.py). SKY WINDOW asks it."""
        at = (round(lat, 2), round(lon, 2))
        if not (self._sky and self._sky[0] == at and time.time() - self._sky[1] < (1800 if self._sky[2] else 60)):
            try:
                h = (await skydata.answer("forecast", {"latitude": at[0], "longitude": at[1], "hourly": "cloud_cover", "timezone": "auto", "timeformat": "unixtime", "forecast_days": 7}, 3.0))["hourly"]
                rows = [(a, c) for a, c in zip(h["time"], h["cloud_cover"]) if c is not None]
            except Exception:
                rows = []
            self._sky = (at, time.time(), rows)
        a, c = min(self._sky[2], key=lambda x: abs(x[0] - t), default=(0, None))
        return c if abs(a - t) <= 5400 else None

    async def get(self, lat: float | None = None, lon: float | None = None) -> dict | None:
        use_lat = float(lat) if lat is not None else self.lat
        use_lon = float(lon) if lon is not None else self.lon
        key = f"{use_lat:.3f},{use_lon:.3f}"
        cached = self._cache.get(key)
        if cached and time.time() < cached[1]:
            return cached[0]
        # the dashboard asks 2-3 times at load (IP geo, then GPS) — share one upstream call
        if key in self._inflight:
            return await asyncio.shield(self._inflight[key])
        fut = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            res = await self._fetch(use_lat, use_lon, lat, lon, key, cached)
            fut.set_result(res)
            return res
        except Exception as e:                   # never leave waiters hanging
            fut.set_result({"error": str(e)})
            return {"error": str(e)}
        finally:
            self._inflight.pop(key, None)

    async def _fetch(self, use_lat, use_lon, lat, lon, key, cached):
        try:
            # well under the dashboard's own 15 s limit; a slow answer goes on arriving and is there at the next look
            payload = await skydata.answer("forecast", {
                "latitude": use_lat, "longitude": use_lon, "timezone": "auto", "daily": ",".join(DAILY.values()),
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,apparent_temperature,is_day,wind_gusts_10m"}, 10.0)
            data = payload.get("current", {}) or {}
        except Exception as e:
            if self.hub:
                await self.hub.broadcast({
                    "type": "log", "level": "warn",
                    "msg": f"weather fetch failed ({key}): {e}",
                })
            # serve the last good reading (marked stale) rather than an error
            last = cached or self._stale.get(key)
            if last:
                return {**last[0], "stale": True}
            return {"error": "weather service unreachable — retrying shortly"}

        code = data.get("weather_code")
        code = int(code) if isinstance(code, (int, float)) else None        # v10.1: no code is "unknown", it used to become 0 = "Clear"
        day = data.get("is_day") != 0
        seen = payload.get("measured")
        result = {
            "city": self.city if (lat is None and lon is None) else "Your location",
            "lat": use_lat,
            "lon": use_lon,
            "temp_c": data.get("temperature_2m"),
            "feels_c": data.get("apparent_temperature"),
            "humidity": data.get("relative_humidity_2m"),
            "wind_kmh": data.get("wind_speed_10m"),
            "code": code,
            "is_day": day,
            "label": WMO_LABELS.get(code, "—"),
            "glyph": (None if day else NIGHT_GLYPH.get(code)) or WMO_GLYPH.get(code, "◐"),
            "daily": days(payload),
            "utc_offset_s": payload.get("utc_offset_seconds"),
            "fetched_at": time.time(),
            "gust_kmh": data.get("wind_gusts_10m"),
            "measured": seen and {"by": seen["name"], "km": seen["km"], "at": seen["at"]},      # None: nobody measures near here, "now" is calculated
            "source": f"measured at {seen['name']}, forecast {payload.get('by')}" if seen else payload.get("by") or "NOAA GFS",
            "source_url": skydata.PAGES["now" if seen else "forecast"][1],
        }
        result |= {k: result["daily"][0].get(k) for k in ("high_c", "low_c", "rain_pct", "uv", "sunrise", "sunset")} if result["daily"] else {}
        # 5-minute cache per coord pair; the last good reading is kept for outages
        self._cache[key] = (result, time.time() + 300)
        self._stale[key] = (result, 0)
        self.last_ok = time.time()
        return result
