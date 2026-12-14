"""Application-local date and time helpers for deadlines and reminders."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app


def local_now():
    zone_name = current_app.config.get("TIMEZONE", "Asia/Kolkata")
    try:
        return datetime.now(ZoneInfo(zone_name)).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        if zone_name in {"Asia/Kolkata", "Asia/Calcutta"}:
            return datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
        current_app.logger.warning("Unknown BLOOM_TIMEZONE %r; using system local time", zone_name)
        return datetime.now()
