import difflib
import io
import zipfile
import xml.etree.ElementTree as ET

import httpx

from nt.config import WatchEntry
from nt.models import Stock

CORP_CODE_URL = "https://opendart.fss.or.kr/api/corpCode.xml"


class AmbiguousStockError(Exception):
    def __init__(self, name: str, candidates: list[tuple[str, str, str]]):
        self.name = name
        self.candidates = candidates
        super().__init__(f"'{name}' 을(를) 상장사 하나로 확정할 수 없음. 후보: {candidates}")


def parse_corp_xml(data: bytes) -> list[dict]:
    root = ET.fromstring(data)
    return [{k: (el.findtext(k) or "").strip() for k in ("corp_code", "corp_name", "stock_code")}
            for el in root.iter("list")]


def fetch_corp_codes(api_key: str, client: httpx.Client | None = None) -> list[dict]:
    client = client or httpx.Client(timeout=60)
    resp = client.get(CORP_CODE_URL, params={"crtfc_key": api_key})
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        return parse_corp_xml(zf.read(zf.namelist()[0]))


def resolve(entries: list[WatchEntry], corp_list: list[dict]) -> list[Stock]:
    listed = [c for c in corp_list if c["stock_code"]]
    out = []
    for e in entries:
        if e.stock_code and e.corp_code:
            out.append(Stock(stock_code=e.stock_code, corp_code=e.corp_code, name=e.name))
            continue
        hits = [c for c in listed if c["corp_name"] == e.name]
        if len(hits) != 1:
            names = list(dict.fromkeys(c["corp_name"] for c in listed))
            close = difflib.get_close_matches(e.name, names, n=5, cutoff=0.3)
            partial = [n for n in names if e.name in n or n in e.name]
            picked = list(dict.fromkeys(close + partial))[:5]
            cands = [(c["corp_name"], c["stock_code"], c["corp_code"]) for n in picked
                     for c in listed if c["corp_name"] == n]
            raise AmbiguousStockError(e.name, cands)
        h = hits[0]
        out.append(Stock(stock_code=h["stock_code"], corp_code=h["corp_code"], name=h["corp_name"]))
    return out
