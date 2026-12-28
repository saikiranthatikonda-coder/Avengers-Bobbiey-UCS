"""Autonomous routines.

v10.3: the agents no longer report in turns. Every three minutes each of them used to say its status, and such a line looked like the answer to
what the operator had just said. An agent speaks when it is asked, or when something has really changed (the anomaly alert below, reminders,
threats). BUCS_AGENT_REPORTS=1 in .env brings the round of reports back.
"""

import os
import time
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger


# (agent_key, initial_delay_seconds). Each agent fires every 180 s.
SPEECH_ROTATION: list[tuple[str, float]] = [
    ("jarvis",   2.0),
    ("stark",   20.0),
    ("captain", 38.0),
    ("widow",   56.0),
    ("hulk",    74.0),
    ("vision",  92.0),
    ("thor",   110.0),
    ("hawkeye", 128.0),
    ("doom",   146.0),
    ("bob",    164.0),
]

CYCLE_SECONDS = 180


def schedule_all(team, news, sysmon, hub, agenda=None, tts=None, insights=None,
                 threats=None, gcal=None, memory=None,
                 orchestrator=None) -> AsyncIOScheduler:
    sched = AsyncIOScheduler()
    now = datetime.now()

    # ── round-robin voiced ticks ─────────────────────────────────
    for key, delay_s in SPEECH_ROTATION if os.getenv("BUCS_AGENT_REPORTS") == "1" else ():
        agent = team.get(key)
        if not agent:
            continue
        sched.add_job(
            agent.tick,
            IntervalTrigger(seconds=CYCLE_SECONDS),
            next_run_time=now + timedelta(seconds=delay_s),
            id=f"tick-{key}",
            max_instances=1,
            coalesce=True,
        )

    # ── shared services ──────────────────────────────────────────
    async def pull_news():
        await news.fetch_top()

    told: dict = {"which": set(), "t": 0.0}

    async def hawkeye_anomaly_alert():
        m = sysmon.latest
        if not m:
            return
        flags = []
        if m["cpu"] > 90:  flags.append(f"CPU {m['cpu']:.0f}%")
        if m["mem"] > 90:  flags.append(f"MEM {m['mem']:.0f}%")
        if m["disk"] > 95: flags.append(f"DISK {m['disk']:.0f}%")
        which = {f.split()[0] for f in flags}
        news = which - told["which"] or (which and time.time() - told["t"] > 1800)     # once, not every 30 seconds
        told["which"] = which | (told["which"] if time.time() - told["t"] < 300 else set())     # around the limit it goes up and down
        if news:
            told["t"] = time.time()
            msg = "Vitals critical: " + " / ".join(flags)
            await team["hawkeye"]._emit("alert", msg=msg, level="warn")
            await hub.broadcast({"type": "log", "level": "warn", "msg": msg})

    sched.add_job(pull_news, IntervalTrigger(minutes=10),
                  next_run_time=now + timedelta(seconds=8))
    sched.add_job(hawkeye_anomaly_alert, IntervalTrigger(seconds=30))

    if agenda is not None:
        async def agenda_check():
            await agenda.check_reminders(tts=tts)
        sched.add_job(agenda_check, IntervalTrigger(seconds=30),
                      next_run_time=now + timedelta(seconds=15),
                      max_instances=1, coalesce=True)

    if insights is not None:
        async def insights_tick():
            await insights.generate()
        sched.add_job(insights_tick, IntervalTrigger(seconds=90),
                      next_run_time=now + timedelta(seconds=20),
                      max_instances=1, coalesce=True)

        # Vision Digest: continuous synthesis every 3 min (first at +25 s)
        async def digest_tick():
            await insights.digest()
        sched.add_job(digest_tick, IntervalTrigger(minutes=3),
                      next_run_time=now + timedelta(seconds=25),
                      max_instances=1, coalesce=True)

        # daily executive briefing at 08:30 local — text only since v9.3: the spoken morning
        # brief is the SITUATION BRIEF (brief.py, 08:00 by default), so mornings aren't spoken twice
        async def daily_briefing():
            await insights.briefing(speak=False)
        sched.add_job(daily_briefing, CronTrigger(hour=8, minute=30),
                      max_instances=1, coalesce=True)

    if threats is not None:
        async def threat_tick():
            await threats.tick()
        sched.add_job(threat_tick, IntervalTrigger(seconds=20),
                      next_run_time=now + timedelta(seconds=8),
                      max_instances=1, coalesce=True)

    if memory is not None:
        # behavioural clock: log an active minute whenever the operator is present
        async def memory_activity_tick():
            try:
                if insights and insights.presence.get("state") in ("active", "idle"):
                    memory.add_active_minute()
            except Exception:
                pass
        sched.add_job(memory_activity_tick, IntervalTrigger(seconds=60),
                      max_instances=1, coalesce=True)

        # distill recent observations into stable long-term facts
        async def memory_synthesis():
            await memory.synthesize()
        sched.add_job(memory_synthesis, IntervalTrigger(minutes=30),
                      next_run_time=now + timedelta(minutes=10),
                      max_instances=1, coalesce=True)

    if orchestrator is not None:
        # Phase 2: Jarvis-led delegation cycle — derive directives from live
        # conditions, assign to specialists, resolve when conditions clear
        async def orchestration_tick():
            await orchestrator.tick()
        sched.add_job(orchestration_tick, IntervalTrigger(seconds=20),
                      next_run_time=now + timedelta(seconds=12),
                      max_instances=1, coalesce=True)

    if gcal is not None and agenda is not None:
        async def google_sync_job():
            if not gcal.token_present():
                return            # not connected yet — sections stay empty (real data only)
            events = await gcal.sync()
            if events is not None:
                agenda.set_events(events)
            mails = await gcal.fetch_emails()
            if mails is not None:
                agenda.set_emails(mails)
            tasks = await gcal.fetch_tasks()
            if tasks is not None:
                agenda.set_tasks(tasks)
            if events is not None or mails is not None:
                await hub.broadcast({
                    "type": "log", "level": "info",
                    "msg": (f"google synced — {len(events or [])} events from "
                            f"{len(gcal.calendars)} calendars · {len(mails or [])} emails · "
                            f"{len(tasks or [])} tasks"),
                })
        sched.add_job(google_sync_job, IntervalTrigger(minutes=5),
                      next_run_time=now + timedelta(seconds=6),
                      max_instances=1, coalesce=True)

    return sched
