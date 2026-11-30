from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


HISTORIC_CALGARY_ZONE = ZoneInfo("America/Edmonton")
ALBERTA_TIME = timezone(timedelta(hours=-6), "ABT")
# Alberta kept the daylight-time offset when the fall clock change was due.
ALBERTA_TIME_START = datetime(2026, 11, 1, 8, tzinfo=UTC)


def calgary_time(timestamp):
    zone = ALBERTA_TIME if timestamp >= ALBERTA_TIME_START else HISTORIC_CALGARY_ZONE
    return timestamp.astimezone(zone)
