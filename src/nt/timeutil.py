from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import holidays

KST = ZoneInfo("Asia/Seoul")
UTC = timezone.utc
_KR_HOLIDAYS = holidays.KR()


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("naive datetime")
    return dt.astimezone(UTC)


def is_business_day_kst(d: date) -> bool:
    return d.weekday() < 5 and d not in _KR_HOLIDAYS


def next_business_day_kst(d: date) -> date:
    n = d + timedelta(days=1)
    while not is_business_day_kst(n):
        n += timedelta(days=1)
    return n


def known_at_for(published_at: datetime, ingested_at: datetime, backfill: bool) -> datetime:
    if not backfill:
        return to_utc(ingested_at)
    kst_day = published_at.astimezone(KST).date()
    return to_utc(datetime.combine(next_business_day_kst(kst_day), time(9, 0), tzinfo=KST))
