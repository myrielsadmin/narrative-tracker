from datetime import date, datetime, time, timedelta

import httpx

from nt.models import RawItem, Stock
from nt.timeutil import KST, known_at_for, to_utc

LIST_URL = "https://opendart.fss.or.kr/api/list.json"
VIEW_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"
CHUNK_DAYS = 90


class DartError(Exception):
    pass


def _chunks(since: date, until: date):
    start = since
    while start <= until:
        end = min(start + timedelta(days=CHUNK_DAYS - 1), until)
        yield start, end
        start = end + timedelta(days=1)


def collect_dart(client: httpx.Client, api_key: str, stock: Stock, since: date, until: date,
                 backfill: bool, now: datetime) -> list[RawItem]:
    items: list[RawItem] = []
    for bgn, end in _chunks(since, until):
        page = 1
        while True:
            resp = client.get(LIST_URL, params={
                "crtfc_key": api_key, "corp_code": stock.corp_code, "bgn_de": bgn.strftime("%Y%m%d"),
                "end_de": end.strftime("%Y%m%d"), "page_no": page, "page_count": 100})
            resp.raise_for_status()
            data = resp.json()
            status = data.get("status")
            if status == "013":
                break
            if status != "000":
                raise DartError(f"{status}: {data.get('message')}")
            for r in data.get("list", []):
                d = datetime.strptime(r["rcept_dt"], "%Y%m%d").date()
                pub = to_utc(datetime.combine(d, time(0, 0), tzinfo=KST))
                items.append(RawItem(
                    stock_code=stock.stock_code, source="dart", external_id=r["rcept_no"], type="filing",
                    title=f"{r['report_nm'].strip()} ({r.get('flr_nm', '').strip()})", body=None,
                    has_full_text=False, url=VIEW_URL.format(r["rcept_no"]), published_at=pub,
                    ingested_at=now, known_at=known_at_for(pub, now, backfill)))
            if page >= int(data.get("total_page", 1)):
                break
            page += 1
    return items
