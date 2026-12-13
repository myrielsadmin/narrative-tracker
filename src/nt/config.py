from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    dart_api_key: str = ""
    naver_client_id: str = ""
    naver_client_secret: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    db_path: Path = Path("data/nt.db")
    krx_id: str = ""
    # "hub" = NAVER API HUB (NCP) keys, "legacy" = old developers.naver.com keys
    naver_api: str = "hub"
    naver_news_url: str = "https://naverapihub.apigw.ntruss.com/search/v1/news"
    krx_pw: str = ""


def export_krx_env(settings: "Settings") -> None:
    """pykrx reads KRX_ID/KRX_PW from os.environ, not from .env."""
    import os
    if settings.krx_id:
        os.environ["KRX_ID"] = settings.krx_id
    if settings.krx_pw:
        os.environ["KRX_PW"] = settings.krx_pw


class WatchEntry(BaseModel):
    name: str
    stock_code: str | None = None
    corp_code: str | None = None


def load_watchlist(path: Path) -> list[WatchEntry]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return [WatchEntry(**e) for e in data.get("stocks", [])]


def save_watchlist(path: Path, entries: list[WatchEntry]) -> None:
    data = {"stocks": [e.model_dump(exclude_none=True) for e in entries]}
    Path(path).write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
