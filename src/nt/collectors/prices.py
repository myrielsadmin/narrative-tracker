from datetime import date
from typing import Callable

from nt.models import PriceBar, Stock


def _pykrx_fetch(fromdate: str, todate: str, ticker: str, adjusted: bool = False):
    from pykrx import stock  # imported lazily: heavy, and prints a login notice on import
    return stock.get_market_ohlcv_by_date(fromdate, todate, ticker, adjusted=adjusted)


def collect_prices(stock: Stock, since: date, until: date, fetch: Callable = _pykrx_fetch) -> list[PriceBar]:
    # unadjusted: adjusted series get rewritten after later corporate actions (look-ahead)
    df = fetch(since.strftime("%Y%m%d"), until.strftime("%Y%m%d"), stock.stock_code, adjusted=False)
    if df is None or df.empty:
        return []
    return [PriceBar(stock_code=stock.stock_code, date=idx.date(), open=float(r["시가"]), high=float(r["고가"]),
                     low=float(r["저가"]), close=float(r["종가"]), volume=int(r["거래량"]))
            for idx, r in df.iterrows()]
