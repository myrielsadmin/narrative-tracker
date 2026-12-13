from datetime import date, datetime, timezone

from nt.db import (connect, finish_run, insert_prices, insert_raw_items, insert_stock,
                   last_published_at, start_run)
from nt.models import PriceBar, RawItem, Stock

UTC = timezone.utc
T = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)


def item(eid="a1", pub=T):
    return RawItem(stock_code="005930", source="naver", external_id=eid, type="news",
                   title="t", body=None, has_full_text=False, url="http://x/" + eid,
                   published_at=pub, ingested_at=T, known_at=T)


def test_connect_idempotent(tmp_path):
    p = tmp_path / "nt.db"
    connect(p).close()
    conn = connect(p)
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"stocks", "raw_items", "prices", "collector_runs"} <= names


def test_insert_raw_items_dedup(tmp_path):
    conn = connect(tmp_path / "nt.db")
    assert insert_raw_items(conn, [item()]) == 1
    assert insert_raw_items(conn, [item()]) == 0
    assert conn.execute("select count(*) from raw_items").fetchone()[0] == 1


def test_prices_dedup(tmp_path):
    conn = connect(tmp_path / "nt.db")
    bar = PriceBar(stock_code="005930", date=date(2026, 12, 11), open=1, high=2, low=1, close=2, volume=10)
    assert insert_prices(conn, [bar, bar]) == 1
    assert insert_prices(conn, [bar]) == 0


def test_stock_insert_and_last_published(tmp_path):
    conn = connect(tmp_path / "nt.db")
    insert_stock(conn, Stock(stock_code="005930", corp_code="00126380", name="삼성전자"))
    insert_stock(conn, Stock(stock_code="005930", corp_code="00126380", name="삼성전자"))
    assert conn.execute("select count(*) from stocks").fetchone()[0] == 1
    assert last_published_at(conn, "005930", "naver") is None
    later = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)
    insert_raw_items(conn, [item("a"), item("b", later)])
    assert last_published_at(conn, "005930", "naver") == later


def test_runs_recorded(tmp_path):
    conn = connect(tmp_path / "nt.db")
    rid = start_run(conn, "daily", "naver", "005930")
    finish_run(conn, rid, "ok", 3, date(2026, 12, 1), None)
    row = conn.execute("select status, n_new, coverage_from from collector_runs").fetchone()
    assert tuple(row) == ("ok", 3, "2026-12-01")


def test_existing_external_ids(tmp_path):
    from nt.db import existing_external_ids
    conn = connect(tmp_path / "nt.db")
    insert_raw_items(conn, [item("a")])
    assert existing_external_ids(conn, "005930", "naver", ["a", "b"]) == {"a"}
    assert existing_external_ids(conn, "005930", "naver", []) == set()
