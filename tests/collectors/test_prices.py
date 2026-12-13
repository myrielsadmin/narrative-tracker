from datetime import date

import pandas as pd

from nt.collectors.prices import collect_prices
from nt.models import Stock

STOCK = Stock(stock_code="005930", corp_code="00126380", name="삼성전자")


def test_collect_prices_maps_columns():
    calls = []

    def fake(fromdate, todate, ticker, adjusted=True):
        calls.append((fromdate, todate, ticker))
        idx = pd.to_datetime(["2026-12-10", "2026-12-11"])
        return pd.DataFrame({"시가": [100, 105], "고가": [110, 108], "저가": [99, 101],
                             "종가": [105, 102], "거래량": [1000, 0], "등락률": [1.0, -2.8]}, index=idx)

    bars = collect_prices(STOCK, date(2026, 12, 10), date(2026, 12, 11), fetch=fake)
    assert calls == [("20261210", "20261211", "005930")]
    assert [(b.date, b.open, b.high, b.low, b.close, b.volume) for b in bars] == [
        (date(2026, 12, 10), 100, 110, 99, 105, 1000),
        (date(2026, 12, 11), 105, 108, 101, 102, 0)]


def test_collect_prices_empty_df():
    assert collect_prices(STOCK, date(2026, 12, 12), date(2026, 12, 13), fetch=lambda *a, **k: pd.DataFrame()) == []
