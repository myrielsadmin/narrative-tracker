from pathlib import Path

import pytest

from nt.config import WatchEntry
from nt.resolver import AmbiguousStockError, parse_corp_xml, resolve

CORP = parse_corp_xml((Path(__file__).parent / "fixtures" / "corpcode_sample.xml").read_bytes())


def test_resolve_exact_listed():
    [s] = resolve([WatchEntry(name="보로노이")], CORP)
    assert (s.stock_code, s.corp_code, s.name, s.market) == ("900003", "00999003", "보로노이", "KR")


def test_resolve_ignores_unlisted_same_name():
    [s] = resolve([WatchEntry(name="삼성전자")], CORP)
    assert (s.stock_code, s.corp_code) == ("005930", "00126380")


def test_resolve_misspelled_raises_with_candidates():
    with pytest.raises(AmbiguousStockError) as ei:
        resolve([WatchEntry(name="보루누이")], CORP)
    assert ei.value.name == "보루누이"
    assert "보로노이" in [n for n, _, _ in ei.value.candidates]


def test_resolve_keeps_already_resolved_entries():
    [s] = resolve([WatchEntry(name="X", stock_code="123456", corp_code="00000001")], CORP)
    assert s.stock_code == "123456"
