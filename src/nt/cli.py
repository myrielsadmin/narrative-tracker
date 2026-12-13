import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from nt import db
from nt.config import Settings, WatchEntry, export_krx_env, load_watchlist, save_watchlist
from nt.models import Stock
from nt.resolver import AmbiguousStockError, fetch_corp_codes, resolve
from nt.runner import run_collect

DEFAULT_WATCHLIST = Path("config/watchlist.yaml")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nt")
    p.add_argument("--watchlist", type=Path, default=DEFAULT_WATCHLIST)
    p.add_argument("--db", type=Path, default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("resolve", help="종목 이름을 DART 기업 목록과 대조해 코드를 확정")
    c = sub.add_parser("collect", help="공시·뉴스·가격 수집")
    c.add_argument("--mode", choices=["daily", "backfill"], required=True)
    c.add_argument("--since", type=date.fromisoformat)
    return p


def main(argv: list[str] | None = None) -> None:
    p = _parser()
    args = p.parse_args(argv)
    settings = Settings()
    export_krx_env(settings)
    db_path = args.db or settings.db_path
    entries = load_watchlist(args.watchlist)

    if args.cmd == "resolve":
        try:
            stocks = resolve(entries, fetch_corp_codes(settings.dart_api_key))
        except AmbiguousStockError as e:
            p.exit(2, f"{e}\nwatchlist 이름을 고친 뒤 다시 실행하세요.\n")
        save_watchlist(args.watchlist, [WatchEntry(name=s.name, stock_code=s.stock_code, corp_code=s.corp_code)
                                        for s in stocks])
        conn = db.connect(db_path)
        for s in stocks:
            db.insert_stock(conn, s)
            print(f"{s.name}\t{s.stock_code}\t{s.corp_code}")
        return

    if args.mode == "backfill" and args.since is None:
        p.error("--mode backfill 에는 --since 가 필요합니다")
    if any(not (e.stock_code and e.corp_code) for e in entries):
        p.exit(2, "코드가 확정되지 않은 종목이 있습니다. 먼저 `nt resolve` 를 실행하세요.\n")
    stocks = [Stock(stock_code=e.stock_code, corp_code=e.corp_code, name=e.name) for e in entries]
    conn = db.connect(db_path)
    summary = run_collect(conn, settings, stocks, args.mode, args.since, datetime.now(timezone.utc))
    for name, counts in summary.per_stock.items():
        print(name, counts)
    if summary.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
