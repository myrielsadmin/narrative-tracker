import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from nt.models import PriceBar, RawItem, Stock

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks (
  stock_code TEXT PRIMARY KEY, corp_code TEXT NOT NULL, name TEXT NOT NULL,
  market TEXT NOT NULL, added_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS raw_items (
  id INTEGER PRIMARY KEY, stock_code TEXT NOT NULL, source TEXT NOT NULL,
  external_id TEXT NOT NULL, type TEXT NOT NULL, title TEXT NOT NULL, body TEXT,
  has_full_text INTEGER NOT NULL, url TEXT NOT NULL, published_at TEXT NOT NULL,
  ingested_at TEXT NOT NULL, known_at TEXT NOT NULL, lang TEXT NOT NULL,
  UNIQUE(stock_code, source, external_id));
CREATE INDEX IF NOT EXISTS ix_raw_stock_pub ON raw_items(stock_code, source, published_at);
CREATE TABLE IF NOT EXISTS prices (
  stock_code TEXT NOT NULL, date TEXT NOT NULL, open REAL, high REAL, low REAL,
  close REAL, volume INTEGER, ingested_at TEXT NOT NULL, UNIQUE(stock_code, date));
CREATE TABLE IF NOT EXISTS collector_runs (
  id INTEGER PRIMARY KEY, mode TEXT NOT NULL, collector TEXT NOT NULL,
  stock_code TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT, n_new INTEGER, coverage_from TEXT, hit_cap INTEGER, error TEXT);
"""


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def insert_stock(conn: sqlite3.Connection, stock: Stock) -> None:
    conn.execute("INSERT OR IGNORE INTO stocks(stock_code, corp_code, name, market, added_at) VALUES (?,?,?,?,?)",
                 (stock.stock_code, stock.corp_code, stock.name, stock.market, _iso(datetime.now(timezone.utc))))
    conn.commit()


def insert_raw_items(conn: sqlite3.Connection, items: list[RawItem]) -> int:
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO raw_items(stock_code, source, external_id, type, title, body, has_full_text,"
        " url, published_at, ingested_at, known_at, lang) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(i.stock_code, i.source, i.external_id, i.type, i.title, i.body, int(i.has_full_text), i.url,
          _iso(i.published_at), _iso(i.ingested_at), _iso(i.known_at), i.lang) for i in items])
    conn.commit()
    return conn.total_changes - before


def insert_prices(conn: sqlite3.Connection, bars: list[PriceBar], ingested_at: datetime | None = None) -> int:
    ing = _iso(ingested_at or datetime.now(timezone.utc))
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO prices(stock_code, date, open, high, low, close, volume, ingested_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        [(b.stock_code, b.date.isoformat(), b.open, b.high, b.low, b.close, b.volume, ing) for b in bars])
    conn.commit()
    return conn.total_changes - before


def start_run(conn: sqlite3.Connection, mode: str, collector: str, stock_code: str) -> int:
    cur = conn.execute("INSERT INTO collector_runs(mode, collector, stock_code, started_at) VALUES (?,?,?,?)",
                       (mode, collector, stock_code, _iso(datetime.now(timezone.utc))))
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id: int, status: str, n_new: int, coverage_from: date | None, error: str | None,
               hit_cap: bool | None = None) -> None:
    # collector_runs is an operational log: the one table exempt from append-only (see plan Global Constraints)
    conn.execute("UPDATE collector_runs SET finished_at=?, status=?, n_new=?, coverage_from=?, hit_cap=?, error=?"
                 " WHERE id=?", (_iso(datetime.now(timezone.utc)), status, n_new,
                                 coverage_from.isoformat() if coverage_from else None,
                                 None if hit_cap is None else int(hit_cap), error, run_id))
    conn.commit()


def last_published_at(conn, stock_code: str, source: str) -> datetime | None:
    row = conn.execute("SELECT max(published_at) FROM raw_items WHERE stock_code=? AND source=?",
                       (stock_code, source)).fetchone()
    return datetime.fromisoformat(row[0]) if row and row[0] else None


def existing_external_ids(conn, stock_code: str, source: str, ids: list[str]) -> set[str]:
    found: set[str] = set()
    for k in range(0, len(ids), 500):
        chunk = ids[k:k + 500]
        q = f"SELECT external_id FROM raw_items WHERE stock_code=? AND source=? AND external_id IN ({','.join('?' * len(chunk))})"
        found.update(r[0] for r in conn.execute(q, (stock_code, source, *chunk)))
    return found
