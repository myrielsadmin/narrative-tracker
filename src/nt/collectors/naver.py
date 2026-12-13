import html
import re
import time
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx

from nt.models import RawItem, Stock
from nt.timeutil import known_at_for, to_utc

# Legacy developer-center endpoint (no new keys since 2026; old keys until 2027-06-30 per public guides)
NEWS_URL = "https://openapi.naver.com/v1/search/news.json"
# NAVER API HUB (NCP). Path inferred from the hub's /search/v1/<type> pattern: confirm in the console docs.
HUB_NEWS_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
DISPLAY = 100
MAX_START = 1000
_TAG = re.compile(r"<[^>]+>")


@dataclass
class NaverResult:
    items: list[RawItem]
    coverage_from: datetime | None
    hit_cap: bool


def clean(text: str) -> str:
    return html.unescape(_TAG.sub("", text)).strip()


def collect_naver(client: httpx.Client, cid: str, secret: str, stock: Stock, stop_before: datetime | None,
                  backfill: bool, now: datetime, pause: float = 0.1, url: str = NEWS_URL,
                  header_style: str = "legacy") -> NaverResult:
    if header_style == "hub":
        headers = {"X-NCP-APIGW-API-KEY-ID": cid, "X-NCP-APIGW-API-KEY": secret}
    else:
        headers = {"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": secret}
    items: list[RawItem] = []
    hit_cap = False
    start = 1
    while start <= MAX_START:
        resp = client.get(url, headers=headers,
                          params={"query": f'"{stock.name}"', "display": DISPLAY, "start": start, "sort": "date"})
        resp.raise_for_status()
        rows = resp.json().get("items", [])
        if not rows:
            break
        reached_stop = False
        for r in rows:
            pub = to_utc(parsedate_to_datetime(r["pubDate"]))
            if stop_before is not None and pub < stop_before:
                reached_stop = True
                break
            ext = r.get("originallink") or r["link"]
            items.append(RawItem(
                stock_code=stock.stock_code, source="naver", external_id=ext, type="news",
                title=clean(r["title"]), body=None, has_full_text=False, url=ext, published_at=pub,
                ingested_at=now, known_at=known_at_for(pub, now, backfill)))
        if reached_stop or len(rows) < DISPLAY:
            break
        start += DISPLAY
        if start > MAX_START:
            hit_cap = True
        if pause:
            time.sleep(pause)
    coverage = min((i.published_at for i in items), default=None)
    return NaverResult(items=items, coverage_from=coverage, hit_cap=hit_cap)
