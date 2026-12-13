from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from nt.config import load_watchlist
from nt.models import RawItem

ROOT = Path(__file__).resolve().parents[1]


def test_load_watchlist_names_only():
    entries = load_watchlist(ROOT / "config" / "watchlist.yaml")
    assert [e.name for e in entries] == ["삼성전자", "보로노이", "서진시스템", "한라캐스트"]
    assert all(e.stock_code is None and e.corp_code is None for e in entries)


def test_rawitem_rejects_naive_datetime():
    naive = datetime(2026, 12, 11, 9, 0)
    with pytest.raises(ValidationError):
        RawItem(stock_code="005930", source="naver", external_id="x", type="news",
                title="t", body=None, has_full_text=False, url="http://a",
                published_at=naive, ingested_at=naive, known_at=naive)
