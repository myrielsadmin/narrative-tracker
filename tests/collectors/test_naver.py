import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import respx

from nt.collectors.naver import NEWS_URL, collect_naver
from nt.models import Stock

FX = Path(__file__).parents[1] / "fixtures"
STOCK = Stock(stock_code="005930", corp_code="00126380", name="삼성전자")
NOW = datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc)
UTC = timezone.utc


def fx():
    return json.loads((FX / "naver_news_p1.json").read_text(encoding="utf-8"))


def run(stop_before=None, backfill=False):
    return collect_naver(httpx.Client(), "id", "sec", STOCK, stop_before, backfill, NOW, pause=0)


@respx.mock
def test_naver_pubdate_to_utc():
    page = fx()
    respx.get(NEWS_URL).mock(side_effect=lambda r: httpx.Response(200, json=page if r.url.params["start"] == "1" else {"items": []}))
    res = run()
    assert res.items[0].published_at == datetime(2026, 12, 11, 6, 30, tzinfo=UTC)
    assert res.items[0].external_id == "https://news.example.com/a1"
    assert res.items[1].external_id == "https://n.news.naver.com/a2"
    assert res.hit_cap is False


@respx.mock
def test_naver_query_is_quoted_name():
    route = respx.get(NEWS_URL).mock(return_value=httpx.Response(200, json={"items": []}))
    run()
    p = route.calls[0].request.url.params
    assert p["query"] == '"삼성전자"' and p["sort"] == "date" and p["display"] == "100"


@respx.mock
def test_naver_stops_at_stop_before():
    route = respx.get(NEWS_URL).mock(return_value=httpx.Response(200, json=fx()))
    res = run(stop_before=datetime(2026, 12, 9, 0, 0, tzinfo=UTC))
    assert [i.external_id for i in res.items] == ["https://news.example.com/a1", "https://n.news.naver.com/a2"]
    assert route.call_count == 1


@respx.mock
def test_naver_hit_cap_sets_flag_and_coverage():
    base = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)

    def full_page(request):
        start = int(request.url.params["start"])
        items = []
        for k in range(100):
            n = start - 1 + k
            pub = (base - timedelta(hours=n)).astimezone(timezone(timedelta(hours=9)))
            items.append({"title": f"t{n}", "originallink": f"https://e.com/{n}", "link": f"https://n/{n}",
                          "description": "", "pubDate": pub.strftime("%a, %d %b %Y %H:%M:%S %z")})
        return httpx.Response(200, json={"items": items})

    route = respx.get(NEWS_URL).mock(side_effect=full_page)
    res = run(backfill=True)
    assert route.call_count == 10
    assert len(res.items) == 1000 and res.hit_cap is True
    assert res.coverage_from == base - timedelta(hours=999)


@respx.mock
def test_naver_strips_html():
    page = fx()
    respx.get(NEWS_URL).mock(side_effect=lambda r: httpx.Response(200, json=page if r.url.params["start"] == "1" else {"items": []}))
    assert run().items[0].title == '삼성전자, HBM4 "공급" 확대'


@respx.mock
def test_naver_api_hub_endpoint_and_headers():
    hub = "https://naverapihub.apigw.ntruss.com/search/v1/news"
    route = respx.get(hub).mock(return_value=httpx.Response(200, json={"items": []}))
    collect_naver(httpx.Client(), "id", "sec", STOCK, None, False, NOW, pause=0, url=hub, header_style="hub")
    h = route.calls[0].request.headers
    assert h["X-NCP-APIGW-API-KEY-ID"] == "id" and h["X-NCP-APIGW-API-KEY"] == "sec"
    assert "X-Naver-Client-Id" not in h
