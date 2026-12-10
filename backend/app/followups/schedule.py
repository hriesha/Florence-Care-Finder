"""When a follow-up is due. Stored in UTC, worked out in the family's own zone so DST and
quiet hours come out right."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

WAIT_DAYS = 3                 # how long an office gets before Florence checks in with Dana
NUDGE_AT = time(10, 0)        # local time of day for a check-in


def nudge_due(sent_at: datetime, tz: str, wait_days: int = WAIT_DAYS) -> tuple[datetime, date]:
    """Returns (due_at in UTC, the local date it falls on). Weekends roll to Monday."""
    zone = ZoneInfo(tz)
    day = sent_at.astimezone(zone).date() + timedelta(days=wait_days)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    local = datetime.combine(day, NUDGE_AT, tzinfo=zone)
    return local.astimezone(ZoneInfo("UTC")), day


ASK_AT = time(16, 0)          # on a day the office promised: late enough for them to have called


def nudge_on(promised: date, now: datetime, tz: str) -> tuple[datetime, date]:
    """The office gave a day. Check in that same afternoon, not days later. A weekend day
    rolls to Monday afternoon. If that time has already gone, it's the next working morning."""
    zone = ZoneInfo(tz)
    day = promised
    while day.weekday() >= 5:
        day += timedelta(days=1)
    local = datetime.combine(day, ASK_AT, tzinfo=zone)
    if local <= now.astimezone(zone):
        day = now.astimezone(zone).date() + timedelta(days=1)
        while day.weekday() >= 5:
            day += timedelta(days=1)
        local = datetime.combine(day, NUDGE_AT, tzinfo=zone)
    return local.astimezone(ZoneInfo("UTC")), day


def in_quiet_hours(local: time, quiet_start: time, quiet_end: time) -> bool:
    """Quiet hours usually wrap midnight (21:00 to 08:00)."""
    if quiet_start <= quiet_end:
        return quiet_start <= local < quiet_end
    return local >= quiet_start or local < quiet_end


def quiet_ends(now: datetime, tz: str, quiet_end: time) -> datetime:
    """The next time quiet hours end, in UTC."""
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    end = datetime.combine(local.date(), quiet_end, tzinfo=zone)
    if end <= local:
        end = datetime.combine(local.date() + timedelta(days=1), quiet_end, tzinfo=zone)
    return end.astimezone(ZoneInfo("UTC"))
