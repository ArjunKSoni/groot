"""What still reaches the user during quiet hours, for Settings and `groot quiet-hours`.

Quiet hours hold back heads-ups only. This says so for everything Groot sends,
from the same schedule the timer runs, so the preview and what happens agree.
"""

from dataclasses import dataclass
from datetime import time
from typing import Literal

from groot.config import Settings
from groot.core.scheduler import schedules_from

# held: waits for quiet hours to end. arrives: sent during them. outside: its
# time is not in them. off: turned off in Settings.
Fate = Literal["held", "arrives", "outside", "off"]

# Channels on the machine itself, which can also read a reminder aloud.
SPEAKING_CHANNELS = frozenset({"macos", "linux"})


@dataclass(frozen=True)
class Notice:
    name: str
    fate: Fate
    detail: str


@dataclass(frozen=True)
class Preview:
    summary: str
    notices: tuple[Notice, ...] = ()


def within(moment: time, begin: time, end: time) -> bool:
    """Whether a time of day falls in a window that may run past midnight."""
    if begin < end:
        return begin <= moment < end
    return moment >= begin or moment < end


def preview(settings: Settings) -> Preview:
    window = settings.quiet_window
    if window is None:
        return Preview("No quiet hours are set: everything arrives at any time.")
    if not settings.scheduler_enabled:
        return Preview("Nothing is sent at any time: Scheduler is off in Settings → Schedule.")
    if settings.notify_channel == "none":
        return Preview("Nothing is sent at any time: no notification channel is selected.")
    begin, end = window
    jobs = {schedule.job for schedule in schedules_from(settings)}
    spoken = settings.reminders_aloud and not SPEAKING_CHANNELS.isdisjoint(
        settings.notify_channel.split(",")
    )
    due = "Arrive when due, and are read aloud." if spoken else "Arrive when due."
    return Preview(
        f"From {begin:%H:%M} to {end:%H:%M}, only heads-ups wait.",
        (
            Notice("Heads-ups", "held", f"Wait until {end:%H:%M}.")
            if "heads_up" in jobs
            else Notice("Heads-ups", "off", "Turned off: heads-ups per day is 0."),
            Notice("Reminders", "arrives", due),
            Notice("To-do nudges", "arrives", due),
            Notice("Background run results", "arrives", "Arrive when a run ends."),
            Notice(
                "Mail alerts",
                "arrives",
                f"Arrive within {settings.alert_interval_minutes} min of mail your rules flag.",
            )
            if "mail_alerts" in jobs
            else Notice("Mail alerts", "off", "Turned off: the alert interval is 0."),
            _briefing(settings, begin, end),
        ),
    )


def _briefing(settings: Settings, begin: time, end: time) -> Notice:
    name = "Morning briefing"
    if not settings.briefing_time:
        return Notice(name, "off", "Turned off: no briefing time is set.")
    at = time.fromisoformat(settings.briefing_time)
    if within(at, begin, end):
        return Notice(name, "arrives", f"Arrives at {at:%H:%M}, during quiet hours.")
    return Notice(name, "outside", f"Arrives at {at:%H:%M}, outside quiet hours.")
