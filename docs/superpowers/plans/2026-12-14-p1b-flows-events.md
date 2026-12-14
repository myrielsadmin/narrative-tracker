# P1b: 매매동향·공매도·지수·이벤트 달력 수집 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 설계 v3 §0.2-3의 움직임 분류기가 쓸 정황 데이터를 매일 수집합니다. 수집 대상은 투자자별 순매수, 공매도 잔고, 시장·업종 지수와 동종 종목 가격, 기계적 이벤트 달력(만기일·지수 정기변경·보호예수 해제)입니다. 신용잔고는 출처부터 확인합니다.

**Architecture:**
- P1의 `nt` 패키지에 수집기 3개(`flows`, `shorting`, `index_prices`)와 달력 모듈(`calendar_events`)을 추가합니다.
- 수집기는 P1과 같은 패턴을 따릅니다. 데이터를 가져오는 `fetch` 함수를 주입받아 모델 리스트를 반환하는 순수 함수로 만들고, 저장은 `db` 모듈이 맡습니다.
- `run_collect`에 단계로 끼워 넣으며, 단계마다 실패를 격리하고 `collector_runs`에 기록합니다.
- 달력은 두 가지로 만듭니다. 만기일과 지수 정기변경일은 규칙으로 계산하고, 보호예수 해제와 MSCI 같은 나머지는 `config/events.yaml`에 직접 적습니다.

**Tech Stack:** 기존과 동일(Python 3.11, sqlite3, pykrx, holidays, pyyaml, pytest)

**Spec:** `docs/specs/2026-12-13-narrative-tracker-design.md` §0.2(3), §0.2(8). P1 계획 `docs/superpowers/plans/2026-12-13-p1-collection-db.md`의 Global Constraints를 모두 이어받습니다.

## Global Constraints

- 새 테이블도 모두 append-only이고 `ingested_at`과 `known_at`을 가집니다. 같은 키는 `INSERT OR IGNORE`로 처리해 처음 들어온 값을 유지합니다.
- **확정 지연 규칙**(미래 정보 누수 방지). 수집하는 날짜 범위의 끝과 백필 `known_at`은 이 표를 따릅니다.

  | 데이터 | 수집하는 날짜 범위 | 백필 `known_at` |
  |---|---|---|
  | 투자자별 순매수 | D−1까지 (16:30에는 잠정치) | D+1 영업일 09:00 KST |
  | 공매도 잔고 | D−3 영업일까지 (T+2 공표) | D+3 영업일 09:00 KST |
  | 지수·동종 종목 일봉 | D까지 (P1 가격과 동일) | D+1 영업일 09:00 KST |
  | 계산된 달력 이벤트 | 미리 알려진 일정이므로 해당 없음 | 계산 시각 = `ingested_at` |
  | 수동 달력 이벤트 | 해당 없음 | 파일의 `announced_on` 09:00 KST. 없으면 `ingested_at` |

- 실시간 수집 항목은 P1과 같이 `known_at = ingested_at`입니다.
- pykrx 호출은 종목 하나, 지수 하나씩 순서대로 합니다. 호출 사이에 `pause`(기본 0.5초)를 둡니다.
- 금액 단위는 원(정수)입니다.

## Review Focus

1. **잠정치 저장**: 16:30에 당일 매매동향을 저장하면 잠정치가 첫 값으로 굳습니다. 수집 범위는 D−1까지여야 합니다. → Task 2 `test_daily_range_excludes_today`
2. **공매도 T+2 공표**: 아직 공표되지 않은 날짜를 요청하면 0이나 빈 행이 올 수 있습니다. 0으로 저장되면 안 됩니다. → Task 3 `test_shorting_skips_unpublished_zero_rows`
3. **만기일이 휴장일인 경우**: 둘째 목요일이 공휴일이면 직전 영업일이 만기입니다(예: 추석). → Task 4 `test_expiry_moves_to_previous_business_day`
4. **거래정지·상장 전 날짜**: pykrx가 빈 DataFrame을 돌려줘도 예외 없이 0건으로 처리해야 합니다. → Task 2, 3의 `*_empty_frame`
5. **수동 이벤트 파일의 오타**: 날짜 형식 오류나 watchlist에 없는 종목 코드가 있으면 조용히 건너뛰지 말고 파일과 행 번호를 담은 오류를 내야 합니다. → Task 4 `test_manual_events_bad_row_raises`

---

## File Structure

```
src/nt/
  models.py                    # + FlowRow, ShortRow, IndexBar, CalendarEvent
  db.py                        # + flows, short_balance, index_prices, calendar_events 테이블
  collectors/flows.py          # 투자자별 순매수 (pykrx)
  collectors/shorting.py       # 공매도 잔고 (pykrx)
  collectors/index_prices.py   # 지수 일봉 + 동종 종목 일봉
  calendar_events.py           # 만기·정기변경 계산 + events.yaml 로드
  runner.py                    # 단계 추가
config/events.yaml             # 수동 이벤트 (보호예수 해제, MSCI 등)
config/watchlist.yaml          # + sector_index, peers (선택 항목)
docs/p1b/margin-source-spike.md
```

---

### Task 1: 신용잔고 출처 확인 (spike, 코드 없음)

**Files:**
- Create: `docs/p1b/margin-source-spike.md`

pykrx에는 종목별 신용잔고 함수가 없습니다(12-14 확인). 후보 출처를 조사해 결론만 기록합니다.
- 한국투자증권 KIS Open API: 국내주식 신용잔고 일별추이. 계좌와 앱키가 필요합니다.
- KRX 정보데이터시스템: 종목별 신용 통계가 있는지 확인합니다.
- 금융투자협회 FreeSIS: 시장 전체 신용공여 잔고만 제공하는지 확인합니다.

결론 형식: 출처, 필요한 계정이나 키, 이용약관상 자동 수집 가능 여부, 과거 데이터 기간, 공표 지연.

- [ ] **Step 1:** 컨테이너 프록시가 막는 호스트는 문서로만 확인합니다. 실제 호출은 VM에서 합니다. 결론을 문서에 적습니다.
- [ ] **Step 2:** 사용자에게 선택지를 보고합니다(예: "KIS 계좌가 필요함 / 시장 전체 값만 사용 / 보류"). **사용자가 결정하기 전에는 신용잔고 수집기를 만들지 않습니다.** 분류기는 신용잔고가 없어도 돌아가게 설계합니다(P2).
- [ ] **Step 3:** 커밋 `git commit -m "doc: margin balance source spike"`

### Task 2: 투자자별 순매수 수집기

**Files:**
- Modify: `src/nt/models.py`, `src/nt/db.py`
- Create: `src/nt/collectors/flows.py`
- Test: `tests/collectors/test_flows.py`, `tests/test_db.py`

**Interfaces:**
- Produces:
  - `FlowRow(stock_code: str, date: date, individual: int, foreign: int, institution: int, other_corp: int)`. 값은 순매수 금액(원)입니다.
  - `collect_flows(stock: Stock, since: date, until: date, fetch: Callable) -> list[FlowRow]`
  - `_pykrx_flows(fromdate: str, todate: str, ticker: str)`: `stock.get_market_trading_value_by_date(fromdate, todate, ticker, on="순매수")`를 지연 import로 호출합니다.
  - `db.insert_flows(conn, rows, ingested_at: datetime, known_at_fn: Callable[[date], datetime]) -> int`
  - 테이블 `flows(stock_code, date, individual, foreign_, institution, other_corp, ingested_at, known_at, UNIQUE(stock_code, date))`
- 열 이름 매핑: `개인`→individual, `외국인합계`→foreign, `기관합계`→institution, `기타법인`→other_corp

- [ ] **Step 1: 실패하는 테스트 작성** (fake fetch가 pandas DataFrame을 반환)
  - `test_collect_flows_maps_columns`: 날짜 인덱스 2행 → `FlowRow` 2개. `foreign == 외국인합계` 값
  - `test_collect_flows_empty_frame`: 빈 DataFrame → `[]` **(Review Focus 4)**
  - `test_insert_flows_dedup`: 같은 (종목, 날짜)를 두 번 넣으면 두 번째 반환값이 0이고, 첫 값이 유지됨
- [ ] **Step 2:** `pytest tests/collectors/test_flows.py tests/test_db.py -v` → FAIL
- [ ] **Step 3: 구현.** 열이 빠져 있으면 `KeyError`를 그대로 올립니다. pykrx 열 이름이 바뀌면 조용히 0으로 저장하지 않고 실패해야 합니다.
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `git commit -m "add investor flows collector"`

### Task 3: 공매도 잔고 수집기

**Files:**
- Modify: `src/nt/models.py`, `src/nt/db.py`
- Create: `src/nt/collectors/shorting.py`
- Test: `tests/collectors/test_shorting.py`

**Interfaces:**
- Produces:
  - `ShortRow(stock_code: str, date: date, balance_shares: int, balance_value: int, ratio: float)`
  - `collect_shorting(stock: Stock, since: date, until: date, fetch: Callable) -> list[ShortRow]`
  - `_pykrx_shorting(fromdate, todate, ticker)`: `stock.get_shorting_balance_by_date`
  - `db.insert_short_balance(conn, rows, ingested_at, known_at_fn) -> int`
  - 테이블 `short_balance(stock_code, date, balance_shares, balance_value, ratio, ingested_at, known_at, UNIQUE(stock_code, date))`
- 열 매핑: `공매도잔고`→balance_shares, `공매도금액`→balance_value, `비중`→ratio

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_collect_shorting_maps_columns`
  - `test_collect_shorting_empty_frame` → `[]`
  - `test_shorting_skips_unpublished_zero_rows`: 마지막 행이 잔고·금액 모두 0이고 그 앞 행은 0이 아니면 마지막 행을 버림 **(Review Focus 2)**. 모든 행이 0인 종목(공매도 없음)은 유지합니다.
- [ ] **Step 2:** → FAIL
- [ ] **Step 3: 구현.** "끝에서부터 연속된 0 행" 중 앞에 0이 아닌 값이 있는 경우만 잘라냅니다.
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `git commit -m "add short balance collector"`

### Task 4: 이벤트 달력

**Files:**
- Modify: `src/nt/models.py`, `src/nt/db.py`
- Create: `src/nt/calendar_events.py`, `config/events.yaml`
- Test: `tests/test_calendar_events.py`

**Interfaces:**
- Consumes: `timeutil.is_business_day_kst`, `next_business_day_kst`
- Produces:
  - `CalendarEvent(event_date: date, kind: Literal["option_expiry","quad_expiry","kospi200_rebalance","msci_rebalance","lockup_expiry","other"], stock_code: str | None, note: str, source: Literal["computed","manual"], announced_on: date | None)`. `stock_code=None`이면 시장 전체 이벤트입니다.
  - `expiry_date(year: int, month: int) -> date`: 둘째 목요일. 휴장이면 직전 영업일로 당깁니다.
  - `computed_events(start: date, end: date) -> list[CalendarEvent]`
    - 매월 `option_expiry`. 3·6·9·12월은 `quad_expiry`로 표시합니다.
    - `kospi200_rebalance`: 6월·12월 만기일 다음 영업일
  - `load_manual_events(path: Path, known_codes: set[str]) -> list[CalendarEvent]`
  - `db.insert_events(conn, events, ingested_at) -> int`
  - 테이블 `calendar_events(event_date, kind, stock_code, note, source, announced_on, ingested_at, known_at, UNIQUE(event_date, kind, stock_code))`
- `events.yaml` 형식: `events: [{date: 2027-01-15, kind: lockup_expiry, stock_code: "310210", note: "상장 1년 보호예수 해제 n주", announced_on: 2026-01-10}]`

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_expiry_date_second_thursday`: `expiry_date(2026, 12) == date(2026, 12, 10)`
  - `test_expiry_moves_to_previous_business_day`: 둘째 목요일이 공휴일인 달을 `holidays.KR`에서 찾아 직전 영업일이 되는지 확인합니다. 테스트 안에서 해당 연월을 계산해 고정값과 함께 단언합니다. **(Review Focus 3)**
  - `test_computed_events_quad_and_rebalance`: 2026-12 구간에 `quad_expiry` 12/10과 `kospi200_rebalance` 12/11이 있음
  - `test_manual_events_bad_row_raises`: 잘못된 날짜, 또는 `known_codes`에 없는 코드 → `ValueError`. 메시지에 `events.yaml`과 행 번호(1부터)가 들어감 **(Review Focus 5)**
  - `test_insert_events_dedup`
- [ ] **Step 2:** → FAIL
- [ ] **Step 3: 구현.** KRX 임시휴장일(12/31 등)은 `holidays.KR`에 없습니다. 이 계획에서는 다루지 않고 P1의 이연된 이슈로 남깁니다.
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `git commit -m "add event calendar (computed + manual)"`

### Task 5: 지수·동종 종목 일봉

**Files:**
- Modify: `src/nt/config.py` (`WatchEntry`에 `sector_index: str | None = None`, `peers: list[str] = []` 추가), `src/nt/models.py`, `src/nt/db.py`
- Create: `src/nt/collectors/index_prices.py`
- Test: `tests/collectors/test_index_prices.py`, `tests/test_config.py`

**Interfaces:**
- Produces:
  - `IndexBar(index_code: str, date: date, close: float, volume: int)`
  - `collect_index(index_code: str, since: date, until: date, fetch: Callable) -> list[IndexBar]`
  - `_pykrx_index(fromdate, todate, code)`: `stock.get_index_ohlcv_by_date`
  - `db.insert_index_bars(conn, bars, ingested_at, known_at_fn) -> int`
  - 테이블 `index_prices(index_code, date, close, volume, ingested_at, known_at, UNIQUE(index_code, date))`
  - 시장 지수는 항상 수집합니다: `MARKET_INDEXES = {"KOSPI": "1001", "KOSDAQ": "2001"}`
  - 동종 종목은 P1의 `collect_prices`와 `prices` 테이블을 그대로 씁니다. 관심 종목이 아니므로 `stocks` 테이블에는 넣지 않습니다.

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_collect_index_maps_close`
  - `test_watchlist_optional_sector_and_peers`: 두 필드가 없는 기존 watchlist도 로드되고, `save_watchlist` 후에도 값이 유지됨
- [ ] **Step 2:** → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `git commit -m "add index and peer price collection"`

### Task 6: 실행기 연결

**Files:**
- Modify: `src/nt/runner.py`, `src/nt/cli.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: Task 2–5의 수집기와 insert 함수, `default_collectors(settings)`
- Produces: `default_collectors`에 `flows`, `shorting`, `index`, `calendar` 키를 추가합니다. `run_collect`는 종목 단계 다음에 시장 단계(지수와 달력)를 한 번 실행합니다.
- 범위 계산은 Global Constraints 표를 따릅니다.
  - daily: flows `[D−10, D−1]`, shorting `[D−12, D−3영업일]`, index `[D−10, D]`
  - backfill: 모두 `since`부터 시작
  - 달력: 오늘부터 +120일 구간을 계산합니다. 수동 파일은 매번 다시 읽습니다(중복은 UNIQUE가 막음).

- [ ] **Step 1: 실패하는 테스트 작성** (fake collectors 주입)
  - `test_daily_range_excludes_today`: flows 수집기가 받은 `until`이 `now`의 KST 날짜보다 하루 이전 영업일 이하 **(Review Focus 1)**
  - `test_shorting_range_lags_three_business_days`
  - `test_backfill_known_at_for_flows_is_next_business_day`: 금요일 행 → 다음 주 월요일 09:00 KST(00:00Z)
  - `test_new_step_failure_isolated`: flows 단계가 예외를 내도 prices와 calendar는 실행되고, `collector_runs`에 error가 기록됨
- [ ] **Step 2:** → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4:** `pytest -q` 전체 → PASS (기존 52개 포함)
- [ ] **Step 5:** 커밋 `git commit -m "wire flows/shorting/index/calendar into collect"`

### Task 7: VM에서 실제 확인

- [ ] **Step 1:** VM에서 `nt collect --mode backfill --since 2025-12-01`을 실행합니다. 확인 사항:
  - 4종목의 `flows`와 `short_balance` 행 수
  - pykrx 열 이름이 매핑과 같은지
  - KRX 로그인(KRX_ID/PW)이 필요한지
- [ ] **Step 2:** `sqlite3 data/nt.db "select kind, count(*) from calendar_events group by 1"`로 달력이 들어갔는지 확인합니다.
- [ ] **Step 3:** 문제가 있으면 수집기를 고치고 테스트를 추가합니다. 실제 응답 샘플을 fixture로 저장합니다(DART 때와 같은 방식).

## 이 계획 밖

- 신용잔고 수집기: Task 1 결론과 사용자 결정 이후에 진행
- 내부자·조회공시 분류: DART `report_nm` 문자열로 P2에서 처리하므로 새 수집은 필요 없음
- 보호예수 해제 자동 수집(KSD 세이브로): 수동 파일로 시작하고 필요성이 확인되면 추가
