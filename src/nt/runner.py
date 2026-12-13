import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Callable, Literal

import httpx

from nt import db
from nt.collectors.article import enrich_bodies
from nt.collectors.dart import collect_dart
from nt.collectors.naver import collect_naver
from nt.collectors.prices import collect_prices
from nt.config import Settings
from nt.models import Stock
from nt.notify import send_telegram
from nt.timeutil import KST

DAILY_DEFAULT_LOOKBACK = timedelta(days=7)
PRICE_LOOKBACK = timedelta(days=10)


@dataclass
class RunSummary:
    per_stock: dict[str, dict[str, int]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    coverage: dict[str, datetime | None] = field(default_factory=dict)
    hit_cap: dict[str, bool] = field(default_factory=dict)


def default_collectors(settings: Settings) -> dict[str, Callable]:
    client = httpx.Client(timeout=30)
    return {
        "dart": lambda s, since, until, bf, now: collect_dart(client, settings.dart_api_key, s, since, until, bf, now),
        "naver": lambda s, stop, bf, now: collect_naver(client, settings.naver_client_id,
                                                        settings.naver_client_secret, s, stop, bf, now,
                                                        url=settings.naver_news_url,
                                                        header_style=settings.naver_api),
        "prices": collect_prices,
        "enrich": lambda items: enrich_bodies(client, items),
    }


def redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def _new_only(conn, stock_code, source, items):
    seen = db.existing_external_ids(conn, stock_code, source, [i.external_id for i in items])
    return [i for i in items if i.external_id not in seen]


def run_collect(conn, settings: Settings, stocks: list[Stock], mode: Literal["daily", "backfill"],
                since: date | None, now: datetime, collectors: dict | None = None,
                notify: Callable[[str], None] | None = None) -> RunSummary:
    c = collectors or default_collectors(settings)
    notify = notify or (lambda t: send_telegram(settings.telegram_bot_token, settings.telegram_chat_id, t))
    backfill = mode == "backfill"
    if backfill and since is None:
        raise ValueError("backfill needs --since")
    today = now.astimezone(KST).date()
    secrets = [settings.dart_api_key, settings.naver_client_id, settings.naver_client_secret,
               settings.telegram_bot_token, settings.krx_pw]
    summary = RunSummary()

    for s in stocks:
        counts = summary.per_stock.setdefault(s.name, {})

        def step(name, fn):
            rid = db.start_run(conn, mode, name, s.stock_code)
            try:
                n, cov, cap = fn()
                db.finish_run(conn, rid, "ok", n, cov, None, cap)
                counts[name] = n
            except Exception as e:  # isolate one collector's failure from the rest
                db.finish_run(conn, rid, "error", 0, None, redact(traceback.format_exc()[-2000:], secrets))
                summary.errors.append(redact(f"{s.name}/{name}: {type(e).__name__}: {e}", secrets))

        def lookback(source) -> datetime:
            if backfill:
                return datetime.combine(since, time(0, 0), tzinfo=KST)
            last = db.last_published_at(conn, s.stock_code, source)
            return (last - timedelta(days=1)) if last else now - DAILY_DEFAULT_LOOKBACK

        def do_dart():
            items = c["dart"](s, lookback("dart").astimezone(KST).date(), today, backfill, now)
            return db.insert_raw_items(conn, items), None, None

        def do_naver():
            res = c["naver"](s, lookback("naver"), backfill, now)
            fresh = c["enrich"](_new_only(conn, s.stock_code, "naver", res.items))
            summary.coverage[s.name] = res.coverage_from
            summary.hit_cap[s.name] = res.hit_cap
            cov = res.coverage_from.astimezone(KST).date() if res.coverage_from else None
            return db.insert_raw_items(conn, fresh), cov, res.hit_cap

        def do_prices():
            start = since if backfill else (now - PRICE_LOOKBACK).astimezone(KST).date()
            return db.insert_prices(conn, c["prices"](s, start, today), ingested_at=now), None, None

        step("dart", do_dart)
        step("naver", do_naver)
        step("prices", do_prices)

    lines = []
    if summary.errors:
        lines.append("⚠️ 수집 오류")
        lines += [f"• {e}" for e in summary.errors]
    capped = [n for n, cap in summary.hit_cap.items() if cap]
    if capped and not backfill:
        lines.append("⚠️ 네이버 1,000건 상한 도달: 수집 창의 오래된 뉴스가 누락됐을 수 있음")
        lines += [f"• {n} (확보 시작 {summary.coverage[n].astimezone(KST):%Y-%m-%d %H:%M})" for n in capped]
    if backfill:
        lines.append(f"📚 백필 완료 (since {since.isoformat()})")
        for name, cov in summary.coverage.items():
            cap = " (상한 도달)" if summary.hit_cap.get(name) else ""
            day = cov.astimezone(KST).date().isoformat() if cov else "없음"
            lines.append(f"• {name} 뉴스 확보 시작일 {day}{cap} · 신규 {summary.per_stock[name]}")
    if lines:
        try:
            notify(redact("\n".join(lines), secrets))
        except Exception as e:  # data is already committed; a failed alert must not crash the run
            summary.errors.append(redact(f"notify: {e}", secrets))
    return summary
