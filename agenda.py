"""Calendar + Inbox with mock data and voice-reminder logic.

The data is synthetic so you can demo the full pipeline (UI cards + JARVIS
voice alerts) without setting up Google OAuth. To wire real Gmail/Calendar:
  1. Create a Google Cloud project, enable Gmail + Calendar APIs.
  2. Create OAuth Desktop credentials, drop credentials.json next to this file.
  3. Replace `_seed()` with calls to the Google Python SDK
     (`google-api-python-client`, `google-auth-oauthlib`).
"""

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from source_links import safe_url
import plain


@dataclass
class CalendarEvent:
    title: str
    start: datetime
    duration_min: int
    attendees: list[str] = field(default_factory=list)
    location: str = ""
    priority: str = "normal"  # "high" | "normal"
    calendar: str = ""                  # which Google calendar it came from
    meet_link: str = ""                 # Meet / Zoom / Teams join URL
    meet_provider: str = ""
    organizer: str = ""
    response: str = ""                  # accepted | declined | tentative | needsAction
    attendee_count: int = 0
    url: str = ""                       # Google Calendar htmlLink (the event's source page)
    id: str = ""                        # set for local events (corestore.py); Google ones are read-only
    origin: str = "google"              # "google" | "local" | a connector key (connectors.py: "microsoft", "ics:…")
    notified_10: bool = False
    notified_1: bool = False

    def minutes_until(self) -> float:
        return (self.start - datetime.now()).total_seconds() / 60.0


@dataclass
class Email:
    subject: str
    sender: str
    received: datetime
    priority: str = "normal"  # "priority" | "normal"
    snippet: str = ""
    url: str = ""                       # Gmail web link for this message
    notified: bool = False
    source: str = "Gmail"               # display label of the account it came from
    origin: str = "google"              # "google" | a connector key


class Agenda:
    def __init__(self, hub=None) -> None:
        self.hub = hub
        # REAL DATA ONLY: starts empty; populated by Google Calendar + Gmail
        # sync (google_sync.py). No mock/seed data anywhere.
        self.events: list[CalendarEvent] = []
        self.emails: list[Email] = []
        self.tasks: list[dict] = []    # open Google Tasks (same sign-in)
        self.local_tasks: list[dict] = []   # the operator's own tasks (corestore.py), editable
        self.source = "disconnected"   # "disconnected" | "google" | "connected" (another account feeds data)
        self.ext_tasks: dict[str, list[dict]] = {}     # connector key → open tasks (Microsoft To Do …)
        # v9.1 · AGENDA CHANGE FEED: what changed since the last sync, for the dashboard and every agent
        self.changes: deque = deque(maxlen=120)
        self._primed: set[str] = set()                 # origins whose first sync is done (no flood on start-up)

    # ── real-calendar ingestion (Google sync) ────────────────────
    def set_events(self, raw: list[dict]) -> None:
        """Replace events with synced calendar data, preserving reminder flags
        so reconnects/syncs don't re-fire notifications."""
        old_flags = {(e.title, e.start.isoformat()): (e.notified_10, e.notified_1)
                     for e in self.events}
        new_events: list[CalendarEvent] = []
        for r in raw:
            ev = CalendarEvent(
                title=r["title"], start=r["start"],
                duration_min=r.get("duration_min", 30),
                attendees=r.get("attendees") or [],
                location=r.get("location") or "",
                priority=r.get("priority", "normal"),
                calendar=r.get("calendar") or "",
                meet_link=r.get("meet_link") or "",
                meet_provider=r.get("meet_provider") or "",
                organizer=r.get("organizer") or "",
                response=r.get("response") or "",
                attendee_count=r.get("attendee_count") or len(r.get("attendees") or []),
                url=safe_url(r.get("url")) or "",
            )
            flags = old_flags.get((ev.title, ev.start.isoformat()))
            if flags:
                ev.notified_10, ev.notified_1 = flags
            new_events.append(ev)
        self._diff_events("google", "Google Calendar", [e for e in self.events if e.origin == "google"], new_events)
        self.events = new_events + [e for e in self.events if e.origin != "google"]
        self.source = "google"

    def set_source_events(self, origin: str, label: str, raw: list[dict]) -> None:
        """Events from another connected account (connectors.py). Only that origin's events are replaced."""
        old = [e for e in self.events if e.origin == origin]
        flags = {(e.title, e.start.isoformat()): (e.notified_10, e.notified_1) for e in old}
        new: list[CalendarEvent] = []
        for r in raw:
            try:
                ev = CalendarEvent(title=str(r["title"])[:200], start=r["start"], duration_min=int(r.get("duration_min") or 30),
                                   attendees=list(r.get("attendees") or [])[:20], location=str(r.get("location") or "")[:200],
                                   priority=r.get("priority", "normal"), calendar=label, meet_link=safe_url(r.get("meet_link")) or "",
                                   meet_provider=r.get("meet_provider") or "", organizer=str(r.get("organizer") or "")[:120],
                                   response=r.get("response") or "", attendee_count=int(r.get("attendee_count") or len(r.get("attendees") or [])),
                                   url=safe_url(r.get("url")) or "", origin=origin)
            except (KeyError, TypeError, ValueError):
                continue
            f = flags.get((ev.title, ev.start.isoformat()))
            if f:
                ev.notified_10, ev.notified_1 = f
            new.append(ev)
        self._diff_events(origin, label, old, new)
        self.events = [e for e in self.events if e.origin != origin] + new
        if self.source == "disconnected":
            self.source = "connected"

    def clear_source(self, origin: str) -> None:
        """A disconnected account's data leaves the agenda immediately."""
        self.events = [e for e in self.events if e.origin != origin]
        self.emails = [m for m in self.emails if m.origin != origin]
        self.ext_tasks.pop(origin, None)
        self._primed.discard(origin)
        self._primed.discard("mail:" + origin)

    # ── change feed ──────────────────────────────────────────────
    def _note(self, kind: str, text: str, label: str, start: datetime | None = None) -> None:
        item = {"ts": time.time(), "kind": kind, "text": text[:220], "source": label,
                "start_ts": start.timestamp() if start else None}
        self.changes.append(item)
        if self.hub is None:
            return
        soon = start is not None and kind in ("new", "moved") and 0 <= (start - datetime.now()).total_seconds() <= 3 * 3600
        msgs = [{"type": "agenda-change", **item}, {"type": "log", "level": "warn" if soon or kind == "cancelled" else "info",
                                                    "msg": f"[agenda] {text} · {label}"}]
        if soon:
            msgs.append({"type": "alert", "severity": "warning", "title": f"Agenda update: {text}"[:120],
                         "detail": f"From {label}. The agents have been told.", "source": "agenda · connections",
                         "action": "Check the AGENDA panel."})
        try:
            loop = asyncio.get_running_loop()
            for m in msgs:
                loop.create_task(self.hub.broadcast(m))
        except RuntimeError:
            pass

    def _diff_events(self, origin: str, label: str, old: list, new: list) -> None:
        if origin not in self._primed:                      # first sync of an account: baseline, not "news"
            self._primed.add(origin)
            return
        now = datetime.now()
        fmt = lambda d: d.strftime("%a %d %b %H:%M") if d.date() != now.date() else d.strftime("today %H:%M")
        o_by = {}
        for e in old:
            o_by.setdefault(e.title, []).append(e)
        n_by = {}
        for e in new:
            n_by.setdefault(e.title, []).append(e)
        for t, evs in n_by.items():
            olds = o_by.get(t, [])
            ostarts = {e.start for e in olds}
            for e in evs:
                if e.start in ostarts or e.start + timedelta(minutes=e.duration_min) < now:
                    continue
                if len(olds) == 1 and len(evs) == 1:
                    self._note("moved", f"“{t}” moved from {fmt(olds[0].start)} to {fmt(e.start)}", label, e.start)
                else:
                    self._note("new", f"New: “{t}” {fmt(e.start)}", label, e.start)
        for t, evs in o_by.items():
            if t in n_by and len(n_by[t]) == 1 and len(evs) == 1:
                continue                                    # reported as moved above (or unchanged)
            nstarts = {e.start for e in n_by.get(t, [])}
            for e in evs:
                if e.start not in nstarts and e.start > now:
                    self._note("cancelled", f"Removed / cancelled: “{t}” {fmt(e.start)}", label, e.start)

    def _diff_mail(self, origin: str, label: str, old: list, new: list) -> None:
        key = "mail:" + origin
        if key not in self._primed:
            self._primed.add(key)
            return
        seen = {(m.sender, m.subject) for m in old}
        fresh = [m for m in new if (m.sender, m.subject) not in seen]
        for m in fresh[:5]:
            who = m.sender.split("<")[0].strip() or m.sender
            self._note("mail", f"New {'priority ' if m.priority == 'priority' else ''}mail from {who}: {m.subject}", label)

    def recent_changes(self, since: float = 0, limit: int = 20) -> list[dict]:
        return [c for c in self.changes if c["ts"] > since][-limit:]

    def set_local_events(self, raw: list[dict]) -> None:
        """Replace the operator's own events (created on the dashboard, stored by
        corestore.py). Google events are untouched; reminder flags survive edits that
        keep the start time."""
        old = {e.id: e for e in self.events if e.origin == "local"}
        local: list[CalendarEvent] = []
        for r in raw:
            ev = CalendarEvent(title=r["title"], start=datetime.fromtimestamp(r["start_ts"]),
                               duration_min=r.get("duration_min", 30),
                               location=r.get("location") or "",
                               priority=r.get("priority", "normal"),
                               calendar="Local", id=r["id"], origin="local")
            prev = old.get(ev.id)
            if prev is not None and prev.start == ev.start:
                ev.notified_10, ev.notified_1 = prev.notified_10, prev.notified_1
            local.append(ev)
        self.events = [e for e in self.events if e.origin != "local"] + local

    # ── calendar intelligence ─────────────────────────────────────
    def intelligence(self) -> dict:
        now = datetime.now()
        today = [e for e in self.events
                 if e.start.date() == now.date()
                 and e.start + timedelta(minutes=e.duration_min) > now]
        today.sort(key=lambda e: e.start)

        total_min = sum(e.duration_min for e in today)
        # conflicts: overlapping pairs
        conflicts = 0
        for i in range(len(today) - 1):
            if today[i + 1].start < today[i].start + timedelta(minutes=today[i].duration_min):
                conflicts += 1
        # largest free block between now and 19:00
        day_end = now.replace(hour=19, minute=0, second=0, microsecond=0)
        cursor, largest_block = now, 0
        for e in today:
            if e.start > cursor:
                largest_block = max(largest_block,
                                    int((e.start - cursor).total_seconds() // 60))
            cursor = max(cursor, e.start + timedelta(minutes=e.duration_min))
        if day_end > cursor:
            largest_block = max(largest_block,
                                int((day_end - cursor).total_seconds() // 60))
        # current meeting (started, not ended) vs the next one to start
        current = next((e for e in today if e.start <= now), None)
        upcoming = [e for e in today if e.start > now]
        nxt = upcoming[0] if upcoming else None
        readiness = 100
        if nxt:
            mins = nxt.minutes_until()
            if mins < 5:    readiness = 40
            elif mins < 15: readiness = 60
            elif mins < 45: readiness = 80
            if nxt.priority == "high" and mins < 60:
                readiness -= 15
            if conflicts:
                readiness -= 10 * conflicts
            readiness = max(10, min(100, readiness))
        density = ("heavy" if total_min > 240 else
                   "moderate" if total_min > 120 else "light")
        # meeting preparation suggestions — rule-based, instant, real inputs
        prep: list[str] = []
        if nxt:
            mins = nxt.minutes_until()
            if mins <= 60:
                if nxt.attendees:
                    prep.append(f"Review notes on {', '.join(nxt.attendees[:2])}"
                                + (f" +{len(nxt.attendees) - 2}" if len(nxt.attendees) > 2 else ""))
                if nxt.location:
                    prep.append(f"Location: {nxt.location} — allow transit/join time")
                if nxt.priority == "high":
                    prep.append("High priority — prepare talking points first")
                if mins > 15:
                    prep.append(f"~{int(mins - 5)} min usable before it starts")
                else:
                    prep.append("Wrap the current task now")
        if conflicts:
            prep.append(f"Resolve {plain.many(conflicts, 'overlap')} before they collide")
        return {
            "meetings_today": len(today),
            "meeting_minutes": total_min,
            "density": density,
            "conflicts": conflicts,
            "largest_free_block_min": largest_block,
            "current_title": current.title if current else None,
            "current_ends_min": (round((current.start + timedelta(minutes=current.duration_min)
                                        - now).total_seconds() / 60)
                                 if current else None),
            "next_title": nxt.title if nxt else None,
            "next_in_min": round(nxt.minutes_until(), 1) if nxt else None,
            "next_start_ts": nxt.start.timestamp() if nxt else None,
            "prep": prep[:4],
            "readiness": readiness,
            "source": self.source,
        }

    # ── real Google Tasks ingestion ───────────────────────────────
    def set_tasks(self, raw: list[dict]) -> None:
        self.tasks = [t for t in raw if t.get("title")][:20]

    # ── real-Gmail ingestion ──────────────────────────────────────
    def set_emails(self, raw: list[dict]) -> None:
        """Replace inbox with synced Gmail data, preserving notified flags so
        re-syncs don't re-announce the same priority mail."""
        old_notified = {(m.sender, m.subject) for m in self.emails if m.notified}
        new_mails: list[Email] = []
        for r in raw:
            em = Email(
                subject=r.get("subject") or "(no subject)",
                sender=r.get("sender") or "unknown",
                received=datetime.fromtimestamp((r.get("received_ms") or 0) / 1000)
                         if r.get("received_ms") else datetime.now(),
                priority=r.get("priority", "normal"),
                snippet=r.get("snippet") or "",
                url=safe_url(r.get("url")) or "",
            )
            if (em.sender, em.subject) in old_notified:
                em.notified = True
            new_mails.append(em)
        self._diff_mail("google", "Gmail", [m for m in self.emails if m.origin == "google"], new_mails)
        self.emails = new_mails + [m for m in self.emails if m.origin != "google"]
        self.source = "google"

    def set_source_emails(self, origin: str, label: str, raw: list[dict]) -> None:
        old = [m for m in self.emails if m.origin == origin]
        old_notified = {(m.sender, m.subject) for m in old if m.notified}
        new: list[Email] = []
        for r in raw:
            em = Email(subject=str(r.get("subject") or "(no subject)")[:200], sender=str(r.get("sender") or "unknown")[:160],
                       received=datetime.fromtimestamp(r["received_ts"]) if r.get("received_ts") else datetime.now(),
                       priority=r.get("priority", "normal"), snippet=str(r.get("snippet") or "")[:300],
                       url=safe_url(r.get("url")) or "", source=label, origin=origin)
            em.notified = (em.sender, em.subject) in old_notified
            new.append(em)
        self._diff_mail(origin, label, old, new)
        self.emails = [m for m in self.emails if m.origin != origin] + new
        if self.source == "disconnected":
            self.source = "connected"

    def set_source_tasks(self, origin: str, label: str, raw: list[dict]) -> None:
        self.ext_tasks[origin] = [{"title": str(t.get("title"))[:200], "due": t.get("due"), "status": t.get("status", "open"),
                                   "url": safe_url(t.get("url")) or "", "list": label} for t in raw if t.get("title")][:20]

    def snapshot(self) -> dict:
        now = datetime.now()
        events = []
        for e in self.events:
            if e.start + timedelta(minutes=e.duration_min) <= now:
                continue
            events.append({
                "title": e.title,
                "start_ts": e.start.timestamp(),
                "start_iso": e.start.isoformat(),
                "minutes_until": round(e.minutes_until(), 1),
                "duration_min": e.duration_min,
                "attendees": e.attendees,
                "location": e.location,
                "priority": e.priority,
                "calendar": e.calendar,
                "meet_link": e.meet_link,
                "meet_provider": e.meet_provider,
                "organizer": e.organizer,
                "response": e.response,
                "attendee_count": e.attendee_count,
                "url": e.url,
                "id": e.id,
                "editable": e.origin == "local",
                "source": "Local (this dashboard)" if e.origin == "local" else "Google Calendar" if e.origin == "google" else e.calendar,
                "origin": e.origin,
            })
        events.sort(key=lambda x: x["start_ts"])
        emails = sorted(self.emails, key=lambda m: m.received, reverse=True)
        return {
            "events": events[:6],
            "emails": [{
                "subject": m.subject,
                "sender": m.sender,
                "snippet": m.snippet,
                "ts": m.received.timestamp(),
                "priority": m.priority,
                "url": m.url,
                "source": m.source,
                "origin": m.origin,
            } for m in emails][:8],
            "priority_unread": sum(1 for m in self.emails if m.priority == "priority"),
            "events_today": sum(
                1 for e in self.events
                if e.start.date() == now.date()
                and e.start > now
            ),
            "source": self.source,
            "tasks": ([{**t, "source": "local", "editable": True}
                       for t in self.local_tasks if t.get("status") != "done"]
                      + [{**t, "source": "google"} for t in self.tasks]
                      + [{**t, "source": k} for k, ts in self.ext_tasks.items() for t in ts])[:16],
            "sources": sorted({e.origin for e in self.events if e.origin != "local"} | {m.origin for m in self.emails}
                              | {k for k, v in self.ext_tasks.items() if v}),
            "changes": list(self.changes)[-12:][::-1],
            "local_events": sum(1 for e in self.events if e.origin == "local"),
            "intel": self.intelligence(),
        }

    async def check_reminders(self, tts=None) -> None:
        """Fire voice reminders for upcoming meetings and new priority emails."""
        # ── meetings ────────────────────────────────────────
        for ev in self.events:
            m = ev.minutes_until()
            if not ev.notified_10 and 9.0 <= m <= 10.5:
                ev.notified_10 = True
                msg = (
                    f"Sir, you have {ev.title} in 10 minutes"
                    + (f" with {', '.join(ev.attendees[:2])}." if ev.attendees else ".")
                )
                if self.hub:
                    await self.hub.broadcast({
                        "type": "agenda-alert",
                        "event": ev.title, "in_minutes": 10, "msg": msg,
                    })
                    await self.hub.broadcast({
                        "type": "alert", "severity": "warning",
                        "title": f"{ev.title} — in 10 minutes",
                        "detail": msg, "source": "calendar",
                        "action": "Wrap the current task and prepare.",
                    })
                if tts:
                    await tts.say(msg)
            elif not ev.notified_1 and -0.5 <= m <= 1.2:
                ev.notified_1 = True
                msg = f"Reminder: {ev.title} starts now."
                if self.hub:
                    await self.hub.broadcast({
                        "type": "agenda-alert",
                        "event": ev.title, "in_minutes": 0, "msg": msg,
                    })
                    await self.hub.broadcast({
                        "type": "alert",
                        "severity": "critical" if ev.priority == "high" else "warning",
                        "title": f"{ev.title} — starting now",
                        "detail": msg, "source": "calendar",
                        "action": "Join the meeting.",
                    })
                if tts:
                    await tts.say(msg)

        # ── priority emails (only recent ones) ──────────────
        now = datetime.now()
        for em in self.emails:
            if em.priority != "priority" or em.notified:
                continue
            age_min = (now - em.received).total_seconds() / 60.0
            if age_min < 5:
                em.notified = True
                msg = f"New priority email from {em.sender.split('@')[0]}: {em.subject}."
                if self.hub:
                    await self.hub.broadcast({
                        "type": "inbox-alert",
                        "from": em.sender, "subject": em.subject, "msg": msg,
                    })
                if tts:
                    await tts.say(msg)
            else:
                em.notified = True  # too old to announce; mark to skip future cycles
