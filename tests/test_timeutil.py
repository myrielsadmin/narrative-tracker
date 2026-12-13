from datetime import date, datetime, timedelta, timezone

from nt.timeutil import KST, known_at_for, next_business_day_kst, to_utc

UTC = timezone.utc


def test_known_at_live_equals_ingested():
    pub = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
    ing = datetime(2026, 12, 11, 7, 30, tzinfo=UTC)
    assert known_at_for(pub, ing, backfill=False) == ing


def test_known_at_backfill_friday():
    pub = datetime(2026, 12, 11, 15, 0, tzinfo=KST)
    got = known_at_for(pub, datetime.now(UTC), backfill=True)
    assert got == to_utc(datetime(2026, 12, 14, 9, 0, tzinfo=KST))
    assert got.tzinfo is not None and got.utcoffset() == timedelta(0)


def test_known_at_backfill_holiday():
    pub = datetime(2026, 12, 24, 10, 0, tzinfo=KST)
    got = known_at_for(pub, datetime.now(UTC), backfill=True)
    assert got == to_utc(datetime(2026, 12, 28, 9, 0, tzinfo=KST))


def test_known_at_backfill_uses_kst_date_not_utc_date():
    # 2026-12-10 16:00 UTC == 2026-12-11 01:00 KST (Fri) -> next business day Mon 12-14
    pub = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)
    got = known_at_for(pub, datetime.now(UTC), backfill=True)
    assert got == to_utc(datetime(2026, 12, 14, 9, 0, tzinfo=KST))


def test_next_business_day_skips_weekend():
    assert next_business_day_kst(date(2026, 12, 12)) == date(2026, 12, 14)
