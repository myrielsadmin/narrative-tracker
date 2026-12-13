# P1: 한국 종목 수집·DB·서버 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 관심 한국 종목의 DART 공시, 네이버 뉴스(가능하면 본문 포함), 일봉 가격을 매일 자동으로 수집합니다. 수집 결과는 시점 정보(`published_at`, `ingested_at`, `known_at`)와 함께 append-only SQLite DB에 쌓습니다. 과거 백필도 지원하며, 실행 환경은 Google Cloud VM과 Google Drive 백업입니다.

**Architecture:** 단일 Python 패키지 `nt`입니다.
- 수집기(collector)는 각각 `list[RawItem]`이나 `list[PriceBar]`를 반환하는 순수 함수에 가깝게 만들고, 저장은 `db` 모듈이 맡습니다.
- `nt collect` CLI가 수집기를 순서대로 실행합니다. 수집기 하나가 실패해도 나머지는 계속 실행하고, 실패하면 텔레그램으로 알립니다.
- cron이 매일 16:30 KST에 CLI를 호출합니다. rclone은 DB를 Drive에 백업합니다.

**Tech Stack:** Python 3.11, sqlite3(표준 라이브러리), httpx, pydantic v2, pykrx, trafilatura, holidays, pytest, respx, rclone, cron

**Spec:** `docs/specs/2026-12-13-narrative-tracker-design.md`

## Global Constraints

- 모든 테이블은 append-only입니다. UPDATE와 DELETE는 금지합니다. 단, `collector_runs.finished_at`/`status`만 예외입니다.
- 시각은 모두 UTC ISO-8601 문자열로 저장합니다. 화면에 표시할 때만 KST로 바꿉니다.
- `known_at` 규칙:
  - 실시간 수집 항목은 `known_at = ingested_at`입니다.
  - 백필 항목은 `known_at = published_at + 1 한국 영업일`입니다. 주말과 `holidays.KR` 공휴일은 제외하며, 시각은 그날 09:00 KST로 맞춥니다.
- 본문을 가져올 때는 robots.txt를 지킵니다. 허용되지 않거나 실패하면 `body=None`, `has_full_text=False`로 둡니다.
- 비밀값(API 키)은 `.env`에서만 읽고 저장소에 커밋하지 않습니다. 필요한 키는 `DART_API_KEY`, `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`입니다.
- 서버는 GCP e2-micro(RAM 1GB)입니다. 한 번에 한 종목씩 처리합니다.
- 일일 실행 시각은 16:30 KST입니다.
- 초기 관심 종목은 삼성전자, 보로노이, 서진시스템, 한라캐스트입니다. 다섯 번째 종목은 추후 추가합니다.

## Review Focus

1. **네이버 1,000건 상한**: 삼성전자처럼 기사가 많은 종목은 1,000건이 며칠치밖에 안 됩니다. 백필 결과에 실제로 확보된 가장 오래된 날짜(`coverage_from`)를 기록해야 하며, 조용히 누락되면 안 됩니다. → Task 5
2. **재실행 중복**: 같은 날 두 번 실행하거나 백필과 일일 실행이 겹쳐도 같은 기사나 공시가 두 번 들어가면 안 됩니다. → Task 2
3. **시간대**:
   - 네이버 `pubDate`는 `+0900` RFC-822 형식이고, DART `rcept_dt`는 시각 없이 날짜만 있습니다(00:00 KST로 처리).
   - 둘 다 UTC로 정확히 바꿔야 합니다. → Task 4, 5
4. **공휴일을 낀 `known_at`**: 금요일 공시나 설 연휴 직전 공시는 다음 영업일로 넘어가야 합니다. → Task 2
5. **이름 모호성**: "삼성전자"는 DART에 비슷한 이름이 여럿 있습니다. 정확히 일치하는 상장사가 하나가 아니면 실행을 멈추고 후보를 보여줘야 합니다. 잘못된 종목을 조용히 고르면 안 됩니다. → Task 3

---

## File Structure

```
narrative-tracker/
  pyproject.toml
  .env.example
  config/watchlist.yaml          # 종목 이름 목록 (코드는 Task 3이 확정 후 기록)
  src/nt/
    config.py                    # Settings(.env), load_watchlist
    models.py                    # RawItem, PriceBar, Stock (pydantic)
    timeutil.py                  # to_utc, next_business_day_kst, known_at_for
    db.py                        # 스키마 생성, insert_*, 조회
    resolver.py                  # DART corpCode → Stock
    collectors/dart.py
    collectors/naver.py
    collectors/article.py        # robots 확인 + 본문 추출
    collectors/prices.py
    notify.py                    # 텔레그램 전송
    runner.py                    # run_collect(mode, ...)
    cli.py                       # nt resolve | nt collect
  deploy/setup_vm.sh  deploy/crontab  deploy/backup.sh  deploy/README.md
  tests/...                      # 모듈별 test_*.py, tests/fixtures/
```

---

### Task 1: 프로젝트 뼈대, 설정, 모델

**Files:**
- Create: `pyproject.toml`, `.env.example`, `.gitignore`(`.env`, `data/`), `config/watchlist.yaml`, `src/nt/config.py`, `src/nt/models.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `Settings` (pydantic-settings) 필드: `dart_api_key`, `naver_client_id`, `naver_client_secret`, `telegram_bot_token`, `telegram_chat_id`, `db_path: Path = Path("data/nt.db")`
  - `load_watchlist(path: Path) -> list[WatchEntry]`, 여기서 `WatchEntry(name: str, stock_code: str | None, corp_code: str | None)`
  - `Stock(stock_code: str, corp_code: str, name: str, market: Literal["KR","US"])`
  - `RawItem(stock_code, source: Literal["dart","naver"], external_id: str, type: Literal["filing","news"], title: str, body: str | None, has_full_text: bool, url: str, published_at: datetime, ingested_at: datetime, known_at: datetime, lang: str = "ko")`
  - `PriceBar(stock_code, date: date, open, high, low, close: float, volume: int)`

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_load_watchlist_names_only`: `config/watchlist.yaml`의 이름 4개(삼성전자, 보로노이, 서진시스템, 한라캐스트)를 읽었을 때 `stock_code`가 모두 None이어야 합니다.
  - `test_rawitem_rejects_naive_datetime`: 시간대 정보가 없는 datetime을 넣으면 ValidationError가 나야 합니다.
- [ ] **Step 2: 실패 확인.** `pytest tests/test_config.py -v` → FAIL(ImportError)이면 정상입니다.
- [ ] **Step 3: 구현.** `pyproject.toml`에 console script `nt = "nt.cli:main"`을 등록합니다. `models.py`의 datetime 필드에는 tz-aware 검증기를 붙입니다.
- [ ] **Step 4: 통과 확인.** `pytest tests/test_config.py -v` → PASS
- [ ] **Step 5: 커밋.** `git init`(최초 1회) 후 `git add -A && git commit -m "scaffold nt package, settings, models"`

### Task 2: 시간 유틸과 DB 스키마

**Files:**
- Create: `src/nt/timeutil.py`, `src/nt/db.py`
- Test: `tests/test_timeutil.py`, `tests/test_db.py`

**Interfaces:**
- Consumes: Task 1의 모델
- Produces:
  - `to_utc(dt: datetime) -> datetime`
  - `next_business_day_kst(d: date) -> date`
  - `known_at_for(published_at: datetime, ingested_at: datetime, backfill: bool) -> datetime`
  - `connect(path: Path) -> sqlite3.Connection`: 스키마를 멱등하게 생성합니다.
  - `insert_stock(conn, Stock)`
  - `insert_raw_items(conn, items: list[RawItem]) -> int`: 새로 들어간 건수를 반환합니다.
  - `insert_prices(conn, bars: list[PriceBar]) -> int`
  - `start_run(conn, mode: str, collector: str, stock_code: str) -> int`
  - `finish_run(conn, run_id, status: Literal["ok","error"], n_new: int, coverage_from: date | None, error: str | None)`
  - `last_published_at(conn, stock_code, source) -> datetime | None`
- 테이블:
  - `stocks`
  - `raw_items`: `UNIQUE(source, external_id)`
  - `prices`: `UNIQUE(stock_code, date)`
  - `collector_runs`
  - 칼럼은 Task 1 모델과 같습니다. 중복은 `INSERT OR IGNORE`로 처리합니다.

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_known_at_live_equals_ingested`
  - `test_known_at_backfill_friday`: 2026-12-11(금) 15:00 KST 발행 → 2026-12-14 09:00 KST
  - `test_known_at_backfill_holiday`: 2026-12-24 발행 → 2026-12-28 09:00 KST. 12-25는 공휴일이고 26~27일은 주말입니다.
  - `test_insert_raw_items_dedup`: 같은 `(source, external_id)`를 두 번 넣으면 두 번째 호출은 0을 반환하고 행은 1개여야 합니다. **(Review Focus 2)**
  - `test_prices_dedup`
  - `test_connect_idempotent`
- [ ] **Step 2: 실패 확인.** `pytest tests/test_timeutil.py tests/test_db.py -v` → FAIL
- [ ] **Step 3: 구현.** 공휴일은 `holidays.KR()`로 판정합니다. 스키마는 `CREATE TABLE IF NOT EXISTS`로 만듭니다.
- [ ] **Step 4: 통과 확인.** 위 명령 → PASS
- [ ] **Step 5: 커밋.** `git commit -am "add time rules and append-only sqlite schema"`

### Task 3: 종목 이름 → 코드 확정 (resolver)

**Files:**
- Create: `src/nt/resolver.py`, `tests/fixtures/corpcode_sample.xml`(실제 형식의 일부를 발췌하고, 비슷한 이름 사례를 포함)
- Test: `tests/test_resolver.py`

**Interfaces:**
- Consumes: `Settings.dart_api_key`, `WatchEntry`
- Produces:
  - `fetch_corp_codes(api_key: str) -> list[dict]`: DART `corpCode.xml` zip을 받아 파싱합니다.
  - `resolve(entries: list[WatchEntry], corp_list: list[dict]) -> list[Stock]`
  - `AmbiguousStockError(name, candidates: list[tuple[str,str]])`

규칙:
- `corp_name`이 정확히 일치하고 `stock_code`가 비어 있지 않은(상장) 기업이 **정확히 1개**일 때만 성공으로 봅니다.
- 0개이거나 2개 이상이면 `AmbiguousStockError`를 냅니다. 후보는 부분 일치 상위 5개를 보여줍니다.
- 성공하면 `nt resolve` 명령이 `watchlist.yaml`에 코드를 채워 넣습니다.

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_resolve_exact_listed`
  - `test_resolve_ignores_unlisted_same_name`
  - `test_resolve_misspelled_raises_with_candidates`: "보루누이"를 넣으면 후보 목록에 "보로노이"가 있어야 합니다. **(Review Focus 5)**
- [ ] **Step 2: 실패 확인.** `pytest tests/test_resolver.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** → PASS
- [ ] **Step 5: 커밋.** `git commit -am "resolve stock names via DART corp list"`

### Task 4: DART 공시 수집기

**Files:**
- Create: `src/nt/collectors/dart.py`, `tests/fixtures/dart_list_p1.json`, `tests/fixtures/dart_list_p2.json`
- Test: `tests/collectors/test_dart.py`

**Interfaces:**
- Consumes: `Stock`, `known_at_for`
- Produces: `collect_dart(client: httpx.Client, api_key: str, stock: Stock, since: date, until: date, backfill: bool, now: datetime) -> list[RawItem]`

규칙:
- 사용하는 엔드포인트는 `https://opendart.fss.or.kr/api/list.json`이며, 파라미터는 `corp_code`, `bgn_de`, `end_de`, `page_count=100`입니다.
- `total_page`까지 페이지를 넘깁니다.
- 한 번에 조회하는 기간은 최대 3개월이므로, 그보다 길면 구간을 나눕니다.
- 각 필드는 이렇게 채웁니다.
  - `external_id` = `rcept_no`
  - `url` = `https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}`
  - `published_at` = `rcept_dt` 00:00 KST를 UTC로 바꾼 값
  - `body` = None, `has_full_text` = False (공시 본문 파싱은 P2에서 필요한 공시 유형만 처리)
- 응답의 `status`가 `"013"`(데이터 없음)이면 빈 리스트를 반환합니다. 그 밖의 오류 코드는 `DartError`를 냅니다.

- [ ] **Step 1: 실패하는 테스트 작성** (respx로 mock).
  - `test_collect_dart_paginates`: 2페이지로 나뉜 응답에서 항목 수를 모두 합쳐야 합니다.
  - `test_collect_dart_published_at_utc`: `rcept_dt="20261211"` → `2026-12-10T15:00:00Z` **(Review Focus 3)**
  - `test_collect_dart_splits_long_range`: 7개월 기간이면 요청이 3개 구간으로 나뉘어야 합니다.
  - `test_collect_dart_no_data_013`
  - `test_collect_dart_error_raises`
- [ ] **Step 2: 실패 확인.** `pytest tests/collectors/test_dart.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** → PASS
- [ ] **Step 5: 커밋.** `git commit -am "add DART filings collector"`

### Task 5: 네이버 뉴스 수집기

**Files:**
- Create: `src/nt/collectors/naver.py`, `tests/fixtures/naver_news_p1.json`
- Test: `tests/collectors/test_naver.py`

**Interfaces:**
- Consumes: `Stock`, `known_at_for`
- Produces: `collect_naver(client: httpx.Client, cid: str, secret: str, stock: Stock, stop_before: datetime | None, backfill: bool, now: datetime) -> NaverResult`, 여기서 `NaverResult(items: list[RawItem], coverage_from: datetime | None, hit_cap: bool)`

규칙:
- 엔드포인트는 `https://openapi.naver.com/v1/search/news.json`입니다.
- 파라미터는 `query="\"{stock.name}\""`(따옴표로 정확히 일치하는 구문만 검색), `display=100`, `sort=date`이고, `start`를 1, 101, …, 901로 올려 가며 최대 10번 요청합니다.
- 다음 중 하나에 해당하면 멈춥니다.
  - `pubDate < stop_before`
  - 결과가 0건
  - `start`가 1000을 넘음. 이때는 `hit_cap=True`로 표시합니다.
- 각 필드는 이렇게 채웁니다.
  - `external_id` = `originallink`가 있으면 그것, 없으면 `link`
  - `title`은 HTML 태그와 엔티티를 제거합니다.
  - `body` = None(본문은 Task 6에서 채움)
  - `published_at` = RFC-822 `pubDate`를 UTC로 바꾼 값
- `coverage_from`에는 확보한 가장 오래된 `published_at`을 넣습니다.

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_naver_pubdate_to_utc`: `"Fri, 11 Dec 2026 15:30:00 +0900"` → `06:30Z` **(Review Focus 3)**
  - `test_naver_stops_at_stop_before`
  - `test_naver_hit_cap_sets_flag_and_coverage`: 10페이지가 모두 꽉 찬 경우 `hit_cap=True`이고 `coverage_from`이 가장 오래된 기사 시각이어야 합니다. **(Review Focus 1)**
  - `test_naver_strips_html`
- [ ] **Step 2: 실패 확인.** `pytest tests/collectors/test_naver.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** → PASS
- [ ] **Step 5: 커밋.** `git commit -am "add Naver news collector with coverage tracking"`

### Task 6: 기사 본문 수집 (robots 준수)

**Files:**
- Create: `src/nt/collectors/article.py`
- Test: `tests/collectors/test_article.py`

**Interfaces:**
- Produces: `enrich_bodies(client: httpx.Client, items: list[RawItem], user_agent: str = "nt-research-bot/0.1", max_chars: int = 20000) -> list[RawItem]`. 새 객체를 반환하며, `body`와 `has_full_text`를 채웁니다.

규칙:
- robots.txt는 도메인마다 한 번만 받아서 캐시합니다(`urllib.robotparser`).
- 요청 사이에는 0.5초 간격을 둡니다. 타임아웃은 10초입니다.
- 본문 추출은 `trafilatura.extract`로 합니다.
- 추출된 본문이 200자 미만이면 실패로 처리합니다.

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_enrich_respects_robots_disallow`: 금지된 경우 기사 페이지를 요청하지 않아야 합니다. respx로 요청 0회를 확인합니다.
  - `test_enrich_extracts_body`
  - `test_enrich_short_text_marked_false`
  - `test_enrich_timeout_keeps_item`
- [ ] **Step 2: 실패 확인.** `pytest tests/collectors/test_article.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** → PASS
- [ ] **Step 5: 커밋.** `git commit -am "add robots-aware article body enrichment"`

### Task 7: 가격 수집기

**Files:**
- Create: `src/nt/collectors/prices.py`
- Test: `tests/collectors/test_prices.py`

**Interfaces:**
- Produces: `collect_prices(stock: Stock, since: date, until: date, fetch=pykrx.stock.get_market_ohlcv_by_date) -> list[PriceBar]`. `fetch`를 주입받아 테스트에서 가짜 함수로 바꿀 수 있게 합니다.

규칙:
- pykrx DataFrame의 칼럼(시가, 고가, 저가, 종가, 거래량)을 `PriceBar`로 바꿉니다.
- 거래량이 0인 행(거래정지)도 그대로 저장합니다.

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_collect_prices_maps_columns`
  - `test_collect_prices_empty_df`
- [ ] **Step 2: 실패 확인.** `pytest tests/collectors/test_prices.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** → PASS
- [ ] **Step 5: 커밋.** `git commit -am "add pykrx price collector"`

### Task 8: 실행기, CLI, 텔레그램 알림

**Files:**
- Create: `src/nt/runner.py`, `src/nt/cli.py`, `src/nt/notify.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: Task 2~7의 모든 Produces
- Produces:
  - `run_collect(conn, settings, stocks: list[Stock], mode: Literal["daily","backfill"], since: date | None, now: datetime, collectors: dict | None = None) -> RunSummary`. `collectors`는 테스트에서 주입할 수 있게 합니다.
  - `RunSummary(per_stock: dict[str, dict[str, int]], errors: list[str], coverage: dict[str, datetime | None])`
  - `send_telegram(token, chat_id, text) -> None`
  - CLI 명령:
    - `nt resolve`
    - `nt collect --mode daily`
    - `nt collect --mode backfill --since 2025-01-01`

규칙:
- `daily` 모드:
  - 수집 시작 시점은 `last_published_at`에서 하루를 뺀 날입니다. 경계에서 겹치는 부분은 dedup이 처리합니다.
  - 가격은 최근 10일치를 다시 받습니다.
  - 이 모드의 항목은 `backfill=False`로 처리합니다.
- `backfill` 모드: `since`부터 수집하고, 항목은 `backfill=True`로 처리합니다.
- 실행 단위는 종목 × 수집기입니다.
  - 각 단위마다 `start_run`/`finish_run`을 기록합니다.
  - 예외가 나도 잡아서 기록한 뒤 다음 단위로 넘어갑니다.
- 끝나면 결과를 텔레그램으로 보냅니다.
  - 오류가 있을 때만 경보를 보냅니다.
  - backfill 모드는 항상 커버리지 요약을 보냅니다. 예: `삼성전자 뉴스 확보 시작일 2026-11-20 (상한 도달)`

- [ ] **Step 1: 실패하는 테스트 작성.**
  - `test_runner_isolates_collector_failure`: 네이버가 예외를 내도 DART와 가격 데이터는 저장되고, `errors`에 1건이 기록되어야 합니다.
  - `test_runner_daily_twice_no_duplicates`: 같은 가짜 응답으로 두 번 실행하면 두 번째 실행에서 새 항목이 0건이어야 합니다. **(Review Focus 2)**
  - `test_runner_backfill_sets_known_at_rule`
  - `test_runner_backfill_reports_coverage`
- [ ] **Step 2: 실패 확인.** `pytest tests/test_runner.py -v` → FAIL
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인.** `pytest -v` → 전체 PASS
- [ ] **Step 5: 커밋.** `git commit -am "add collect runner, CLI, telegram alerts"`

### Task 9: 실제 API 연동 확인과 서버 배포

**Files:**
- Create: `deploy/setup_vm.sh`, `deploy/crontab`, `deploy/backup.sh`, `deploy/README.md`

배포 구성:
- `setup_vm.sh`:
  - apt로 `python3.11-venv`, `rclone`, `sqlite3`를 설치합니다.
  - venv를 만들고 `pip install .`을 실행합니다.
  - 시간대는 `Asia/Seoul`로 설정합니다.
- `crontab`:
  - `30 16 * * 1-5`: `nt collect --mode daily`
  - `0 18 * * *`: `backup.sh`
  - 실행 로그는 `data/logs/`에 쌓습니다.
- `backup.sh`:
  - `sqlite3 data/nt.db ".backup data/nt-$(date +%F).db"`로 백업 파일을 만듭니다.
  - `rclone copy`로 `gdrive:narrative-tracker/backups/`에 올립니다.
  - 로컬에는 7일치만 남깁니다.
- `README.md`에 적을 사용자 작업:
  - GCP 프로젝트와 결제 수단 등록, e2-micro VM 생성(us-central1)
  - API 키 4종 발급
  - VM에서 `rclone config`로 Drive를 인증(최초 1회)

- [ ] **Step 1: 로컬에서 실제 키로 resolve 실행.** `nt resolve`
  - 기대 결과: 4종목 모두 코드가 확정되어야 합니다. "보로노이"처럼 오타가 있었던 이름은 후보를 보고 사용자에게 확인받습니다.
- [ ] **Step 2: 짧은 백필 실행.** `nt collect --mode backfill --since <30일 전>`
  - 기대 결과: 4종목 × 3개 수집기가 모두 `ok`여야 합니다. `sqlite3 data/nt.db "select stock_code, source, count(*) from raw_items group by 1,2"`로 0이 아닌 건수를 확인합니다.
- [ ] **Step 3: 재실행으로 중복 확인.** 같은 명령을 다시 실행하면 새 항목이 0건이어야 합니다.
- [ ] **Step 4: VM 배포** (README 절차를 따르며, 사용자 계정이 필요한 단계는 사용자와 함께 진행).
  - 기대 결과: `crontab -l`에 두 줄이 보여야 합니다.
  - 다음 영업일 16:30 이후에 `collector_runs`에 `ok` 행이 생겨야 합니다.
- [ ] **Step 5: 백업 확인.** `deploy/backup.sh`를 수동으로 실행해 Drive에 파일이 생기는지 봅니다.
- [ ] **Step 6: 커밋.** `git add deploy && git commit -m "add GCP VM deploy, cron, Drive backup"`

---

## 이 계획 밖 (다음 계획)

- **P0 실험**: 이 대화 세션에서 4~5종목으로 claim 스키마를 검증합니다. 빅카인즈 과거 뉴스 아카이브를 쓸 수 있는지도 이때 확인합니다.
- **P2 이후**: 내러티브 엔진, 리포트, 대시보드, 신호는 P0에서 스키마를 승인받은 뒤 별도 계획으로 씁니다.
