from datetime import datetime, timezone

import httpx
import respx

from nt.collectors.article import enrich_bodies
from nt.models import RawItem

T = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)
LONG = "<html><body><article><h1>제목</h1>" + "".join(
    f"<p>삼성전자는 이번 분기 메모리 반도체 부문에서 의미 있는 실적 개선을 보였다. 문단 {i}.</p>" for i in range(12)
) + "</article></body></html>"


def item(url):
    return RawItem(stock_code="005930", source="naver", external_id=url, type="news", title="t", body=None,
                   has_full_text=False, url=url, published_at=T, ingested_at=T, known_at=T)


def run(items):
    return enrich_bodies(httpx.Client(), items, pause=0)


@respx.mock
def test_enrich_respects_robots_disallow():
    respx.get("https://blocked.com/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /\n"))
    page = respx.get("https://blocked.com/a").mock(return_value=httpx.Response(200, text=LONG))
    [out] = run([item("https://blocked.com/a")])
    assert page.call_count == 0
    assert out.body is None and out.has_full_text is False


@respx.mock
def test_enrich_extracts_body():
    respx.get("https://ok.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://ok.com/a").mock(return_value=httpx.Response(200, text=LONG))
    [out] = run([item("https://ok.com/a")])
    assert out.has_full_text is True and "메모리 반도체" in out.body


@respx.mock
def test_enrich_short_text_marked_false():
    respx.get("https://ok.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://ok.com/s").mock(return_value=httpx.Response(200, text="<html><body><p>짧음</p></body></html>"))
    [out] = run([item("https://ok.com/s")])
    assert out.body is None and out.has_full_text is False


@respx.mock
def test_enrich_timeout_keeps_item():
    respx.get("https://slow.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://slow.com/a").mock(side_effect=httpx.ReadTimeout("slow"))
    [out] = run([item("https://slow.com/a")])
    assert out.external_id == "https://slow.com/a" and out.has_full_text is False


@respx.mock
def test_enrich_robots_fetched_once_per_domain():
    robots = respx.get("https://ok.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://ok.com/a").mock(return_value=httpx.Response(200, text=LONG))
    respx.get("https://ok.com/b").mock(return_value=httpx.Response(200, text=LONG))
    run([item("https://ok.com/a"), item("https://ok.com/b")])
    assert robots.call_count == 1
