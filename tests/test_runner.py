from datetime import date, datetime, timedelta, timezone

import pytest

from nt.collectors.naver import NaverResult
from nt.config import Settings
from nt.db import connect
from nt.models import PriceBar, RawItem, Stock
from nt.runner import run_collect
from nt.timeutil import KST, known_at_for

UTC = timezone.utc
NOW = datetime(2026, 12, 14, 7, 30, tzinfo=UTC)
STOCK = Stock(stock_code="005930", corp_code="00126380", name="삼성전자")
PUB = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)


def news(eid, backfill, now):
    return RawItem(stock_code="005930", source="naver", external_id=eid, type="news", title="t", body=None,
                   has_full_text=False, url="https://e.com/" + eid, published_at=PUB, ingested_at=now,
                   known_at=known_at_for(PUB, now, backfill))


def filing(eid, backfill, now):
    return news(eid, backfill, now).model_copy(update={"source": "dart", "type": "filing"})


class Fakes:
    def __init__(self, naver_fails=False, hit_cap=False):
        self.naver_fails = naver_fails
        self.hit_cap = hit_cap
        self.enriched = []
        self.naver_stop = []

    def dart(self, stock, since, until, backfill, now):
        return [filing("d1", backfill, now)]

    def naver(self, stock, stop_before, backfill, now):
        self.naver_stop.append(stop_before)
        if self.naver_fails:
            raise RuntimeError("naver down")
        return NaverResult(items=[news("n1", backfill, now), news("n2", backfill, now)],
                           coverage_from=PUB, hit_cap=self.hit_cap)

    def prices(self, stock, since, until):
        return [PriceBar(stock_code="005930", date=date(2026, 12, 11), open=1, high=1, low=1, close=1, volume=1)]

    def enrich(self, items):
        self.enriched.extend(i.external_id for i in items)
        return items

    def as_dict(self):
        return {"dart": self.dart, "naver": self.naver, "prices": self.prices, "enrich": self.enrich}


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "nt.db")


def run(conn, fakes, mode="daily", since=None, now=NOW):
    return run_collect(conn, Settings(), [STOCK], mode, since, now, collectors=fakes.as_dict(), notify=lambda t: None)


def test_runner_isolates_collector_failure(conn):
    s = run(conn, Fakes(naver_fails=True))
    assert s.per_stock["삼성전자"]["dart"] == 1 and s.per_stock["삼성전자"]["prices"] == 1
    assert len(s.errors) == 1 and "naver" in s.errors[0]
    statuses = dict(conn.execute("select collector, status from collector_runs").fetchall())
    assert statuses == {"dart": "ok", "naver": "error", "prices": "ok"}


def test_runner_daily_twice_no_duplicates(conn):
    f = Fakes()
    run(conn, f)
    s2 = run(conn, f, now=NOW + timedelta(days=1))
    assert s2.per_stock["삼성전자"] == {"dart": 0, "naver": 0, "prices": 0}
    assert f.enriched == ["n1", "n2"]  # second run does not re-fetch bodies for known items


def test_runner_backfill_sets_known_at_rule(conn):
    run(conn, Fakes(), mode="backfill", since=date(2026, 12, 1))
    row = conn.execute("select known_at from raw_items where external_id='n1'").fetchone()
    assert datetime.fromisoformat(row[0]) == datetime(2026, 12, 14, 9, 0, tzinfo=KST)
    f = Fakes()
    run(conn, f, mode="backfill", since=date(2026, 12, 1))
    assert f.naver_stop[0] == datetime(2026, 12, 1, 0, 0, tzinfo=KST)


def test_runner_backfill_reports_coverage(conn):
    msgs = []
    run_collect(conn, Settings(), [STOCK], "backfill", date(2026, 12, 1), NOW,
                collectors=Fakes(hit_cap=True).as_dict(), notify=msgs.append)
    assert len(msgs) == 1
    assert "삼성전자" in msgs[0] and "2026-12-11" in msgs[0] and "상한 도달" in msgs[0]


def test_runner_daily_silent_when_ok(conn):
    msgs = []
    run_collect(conn, Settings(), [STOCK], "daily", None, NOW, collectors=Fakes().as_dict(), notify=msgs.append)
    assert msgs == []
