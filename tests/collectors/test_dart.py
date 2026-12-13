import json
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx

from nt.collectors.dart import LIST_URL, DartError, collect_dart
from nt.models import Stock

FX = Path(__file__).parents[1] / "fixtures"
STOCK = Stock(stock_code="005930", corp_code="00126380", name="삼성전자")
NOW = datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc)


def fx(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


def page_router(request):
    page = request.url.params.get("page_no", "1")
    return httpx.Response(200, json=fx(f"dart_list_p{page}.json"))


@respx.mock
def test_collect_dart_paginates():
    respx.get(LIST_URL).mock(side_effect=page_router)
    items = collect_dart(httpx.Client(), "k", STOCK, date(2026, 12, 1), date(2026, 12, 12), False, NOW)
    assert [i.external_id for i in items] == ["20261211000001", "20261210000002", "20261209000003"]
    assert items[0].url == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261211000001"
    assert items[0].type == "filing" and items[0].source == "dart" and items[0].body is None
    assert items[0].known_at == NOW


@respx.mock
def test_collect_dart_published_at_utc():
    respx.get(LIST_URL).mock(side_effect=page_router)
    items = collect_dart(httpx.Client(), "k", STOCK, date(2026, 12, 1), date(2026, 12, 12), False, NOW)
    assert items[0].published_at == datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)


@respx.mock
def test_collect_dart_splits_long_range():
    route = respx.get(LIST_URL).mock(return_value=httpx.Response(200, json={"status": "013", "message": "조회된 데이타가 없습니다."}))
    collect_dart(httpx.Client(), "k", STOCK, date(2026, 1, 1), date(2026, 7, 31), True, NOW)
    ranges = [(c.request.url.params["bgn_de"], c.request.url.params["end_de"]) for c in route.calls]
    assert len(ranges) == 3
    assert ranges[0][0] == "20260101" and ranges[-1][1] == "20260731"


@respx.mock
def test_collect_dart_no_data_013():
    respx.get(LIST_URL).mock(return_value=httpx.Response(200, json={"status": "013", "message": "없음"}))
    assert collect_dart(httpx.Client(), "k", STOCK, date(2026, 12, 1), date(2026, 12, 12), False, NOW) == []


@respx.mock
def test_collect_dart_error_raises():
    respx.get(LIST_URL).mock(return_value=httpx.Response(200, json={"status": "020", "message": "요청 제한 초과"}))
    with pytest.raises(DartError):
        collect_dart(httpx.Client(), "k", STOCK, date(2026, 12, 1), date(2026, 12, 12), False, NOW)


@respx.mock
def test_collect_dart_real_response_shape():
    # captured from the live DART API (2026-12-13), key not included
    respx.get(LIST_URL).mock(return_value=httpx.Response(200, json=fx("dart_list_real_sample.json")))
    items = collect_dart(httpx.Client(), "k", STOCK, date(2026, 12, 1), date(2026, 12, 12), False, NOW)
    assert [i.title for i in items] == [
        "최대주주등소유주식변동신고서 (삼성전자)",
        "조회공시요구(풍문또는보도)에대한답변(미확정) (삼성전자)",
        "임원ㆍ주요주주특정증권등소유상황보고서 (한정훈)"]
    assert items[1].published_at == datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
