"""Regression tests for findings from the final whole-branch review."""
import os
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx

from nt.collectors.article import enrich_bodies
from nt.collectors.prices import collect_prices
from nt.config import Settings, WatchEntry, export_krx_env
from nt.db import connect, existing_external_ids, insert_prices, insert_raw_items
from nt.models import PriceBar, RawItem, Stock
from nt.notify import send_telegram
from nt.resolver import AmbiguousStockError, resolve
from nt.runner import run_collect
from tests.test_runner import NOW, STOCK, Fakes

T = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)


def raw(stock_code, eid="https://e.com/a", url=None):
    return RawItem(stock_code=stock_code, source="naver", external_id=eid, type="news", title="t", body=None,
                   has_full_text=False, url=url or eid, published_at=T, ingested_at=T, known_at=T)


# 1. daily cap must be reported and stored
def test_daily_hit_cap_notifies_and_is_stored(tmp_path):
    conn = connect(tmp_path / "nt.db")
    msgs = []
    run_collect(conn, Settings(), [STOCK], "daily", None, NOW, collectors=Fakes(hit_cap=True).as_dict(),
                notify=msgs.append)
    assert len(msgs) == 1 and "상한" in msgs[0] and "삼성전자" in msgs[0]
    assert conn.execute("select hit_cap from collector_runs where collector='naver'").fetchone()[0] == 1


# 2. same article can belong to two stocks
def test_same_article_kept_for_two_stocks(tmp_path):
    conn = connect(tmp_path / "nt.db")
    assert insert_raw_items(conn, [raw("005930")]) == 1
    assert insert_raw_items(conn, [raw("178320")]) == 1
    assert existing_external_ids(conn, "178320", "naver", ["https://e.com/a"]) == {"https://e.com/a"}
    assert existing_external_ids(conn, "999999", "naver", ["https://e.com/a"]) == set()


# 3. candidates list every listed row with both codes
def test_ambiguous_same_name_lists_every_company():
    corp = [{"corp_code": "001", "corp_name": "동명", "stock_code": "111111"},
            {"corp_code": "002", "corp_name": "동명", "stock_code": "222222"}]
    with pytest.raises(AmbiguousStockError) as ei:
        resolve([WatchEntry(name="동명")], corp)
    assert ("동명", "111111", "001") in ei.value.candidates
    assert ("동명", "222222", "002") in ei.value.candidates


# 4. secrets never reach errors, DB or telegram text
def test_runner_redacts_secrets(tmp_path):
    conn = connect(tmp_path / "nt.db")
    f = Fakes()

    def leaky_dart(*a):
        raise RuntimeError("Server error for url 'https://x/api?crtfc_key=SECRETKEY123'")

    c = f.as_dict() | {"dart": leaky_dart}
    msgs = []
    s = run_collect(conn, Settings(dart_api_key="SECRETKEY123"), [STOCK], "daily", None, NOW,
                    collectors=c, notify=msgs.append)
    stored = conn.execute("select error from collector_runs where collector='dart'").fetchone()[0]
    assert "SECRETKEY123" not in " ".join(s.errors) + stored + " ".join(msgs)
    assert "***" in s.errors[0]


@respx.mock
def test_telegram_error_hides_token():
    respx.post(url__regex=r"https://api\.telegram\.org/.*").mock(return_value=httpx.Response(401))
    with pytest.raises(RuntimeError) as ei:
        send_telegram("TOKEN999", "1", "hi")
    assert "TOKEN999" not in str(ei.value)


# 5. KRX credentials reach pykrx via environment
def test_export_krx_env(monkeypatch):
    monkeypatch.delenv("KRX_ID", raising=False)
    monkeypatch.delenv("KRX_PW", raising=False)
    export_krx_env(Settings(krx_id="me", krx_pw="pw"))
    assert os.environ["KRX_ID"] == "me" and os.environ["KRX_PW"] == "pw"


# 6. unadjusted prices with ingestion time
def test_prices_unadjusted_and_ingested_at(tmp_path):
    import pandas as pd
    seen = {}

    def fake(fromdate, todate, ticker, adjusted=True):
        seen["adjusted"] = adjusted
        return pd.DataFrame({"시가": [1], "고가": [1], "저가": [1], "종가": [1], "거래량": [1]},
                            index=pd.to_datetime(["2026-12-11"]))

    collect_prices(STOCK, date(2026, 12, 11), date(2026, 12, 11), fetch=fake)
    assert seen["adjusted"] is False
    conn = connect(tmp_path / "nt.db")
    insert_prices(conn, [PriceBar(stock_code="005930", date=date(2026, 12, 11), open=1, high=1, low=1, close=1,
                                  volume=1)], ingested_at=T)
    assert conn.execute("select ingested_at from prices").fetchone()[0] == T.isoformat()


# 7. robots.txt redirects are followed
@respx.mock
def test_robots_redirect_followed():
    respx.get("http://r.com/robots.txt").mock(return_value=httpx.Response(301, headers={"Location": "https://r.com/robots.txt"}))
    respx.get("https://r.com/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /\n"))
    page = respx.get("http://r.com/a").mock(return_value=httpx.Response(200, text="x"))
    [out] = enrich_bodies(httpx.Client(), [raw("005930", "http://r.com/a")], pause=0)
    assert page.call_count == 0 and out.has_full_text is False


# 8. one odd URL does not drop the batch
def test_enrich_survives_invalid_url():
    items = [raw("005930", "https://ok.example/a", url="https://[bad")]
    [out] = enrich_bodies(httpx.Client(), items, pause=0)
    assert out.external_id == "https://ok.example/a" and out.has_full_text is False
