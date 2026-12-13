from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel


class Stock(BaseModel):
    stock_code: str
    corp_code: str
    name: str
    market: Literal["KR", "US"] = "KR"


class RawItem(BaseModel):
    stock_code: str
    source: Literal["dart", "naver"]
    external_id: str
    type: Literal["filing", "news"]
    title: str
    body: str | None
    has_full_text: bool
    url: str
    published_at: AwareDatetime
    ingested_at: AwareDatetime
    known_at: AwareDatetime
    lang: str = "ko"


class PriceBar(BaseModel):
    stock_code: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
