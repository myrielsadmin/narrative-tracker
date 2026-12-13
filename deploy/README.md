# 서버 배포 안내 (P1: 수집·DB)

계정과 결제가 필요한 단계는 직접 하셔야 합니다. ★ 표시가 그런 단계입니다.

## 1. API 키 발급 ★
각 키는 서버의 `.env` 파일에만 넣습니다. 채팅에 붙여넣지 마세요.

| 키 | 발급처 | `.env` 항목 |
|---|---|---|
| DART OpenAPI | opendart.fss.or.kr → 인증키 신청 | `DART_API_KEY` |
| 네이버 검색 API | **NAVER API HUB**(네이버 클라우드 콘솔 → Services → Application Service → NAVER API HUB) → 이용 신청 → 앱 등록 시 "검색 – 뉴스" 선택. 2026년부터 developers.naver.com 신규 발급 중단 | `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` (+ `NAVER_NEWS_URL`을 콘솔 문서의 뉴스 검색 주소로 확인) |
| 텔레그램 봇 | 텔레그램에서 @BotFather → /newbot | `TELEGRAM_BOT_TOKEN` |
| 텔레그램 채팅 ID | 봇에게 아무 메시지나 보낸 뒤 `https://api.telegram.org/bot<토큰>/getUpdates` 에서 `chat.id` 확인 | `TELEGRAM_CHAT_ID` |
| (필요 시) KRX 계정 | data.krx.co.kr 회원가입 | `KRX_ID`, `KRX_PW` |

Anthropic API 키는 P2(내러티브 엔진)부터 필요합니다.

## 2. Google Cloud VM 만들기 ★
1. console.cloud.google.com에서 프로젝트를 만들고 결제 수단을 등록합니다. 무료 한도 안에서는 청구되지 않습니다.
2. Compute Engine → VM 인스턴스 만들기
   - 리전: `us-central1` (상시 무료 대상 리전: us-west1, us-central1, us-east1)
   - 머신 유형: `e2-micro`
   - 부팅 디스크: Debian 12, 표준 영구 디스크 30GB
3. 인스턴스 목록에서 "SSH" 버튼으로 접속합니다.

## 3. 설치
```bash
git clone <이 저장소 주소> ~/narrative-tracker
```
```bash
cd ~/narrative-tracker && bash deploy/setup_vm.sh
```
```bash
nano .env
```
`.env`에 1번에서 받은 키를 채워 넣습니다.

## 4. 종목 코드 확정과 첫 수집
```bash
.venv/bin/nt resolve
```
- 4종목의 이름, 종목코드, DART 고유번호가 출력되어야 합니다.
- 이름이 모호하면 후보 목록을 보여주고 멈춥니다. 그때는 `config/watchlist.yaml`을 고친 뒤 다시 실행하세요.

```bash
.venv/bin/nt collect --mode backfill --since 2025-01-01
```
- 과거 데이터를 채웁니다. 본문을 받느라 시간이 걸립니다(종목당 수 분~수십 분).
- 끝나면 텔레그램으로 종목별 "뉴스 확보 시작일"이 옵니다.
- **"상한 도달"** 표시가 있으면 네이버 1,000건 한도 때문에 그 날짜 이전 뉴스는 비어 있다는 뜻입니다.

확인:
```bash
sqlite3 data/nt.db "select stock_code, source, count(*) from raw_items group by 1,2"
```
```bash
.venv/bin/nt collect --mode backfill --since 2025-01-01
```
같은 명령을 다시 실행했을 때 신규 건수가 모두 0이면 중복 방지가 정상입니다. 본문 수집도 다시 하지 않습니다.

## 5. 구글 드라이브 백업 연결 ★ (최초 1회)
```bash
rclone config
```
- `n`(새 원격) → 이름 `gdrive` → 저장소 `drive` → scope `1`(full) 순서로 입력합니다.
- "Use web browser" 질문에는 `n`을 답합니다. 그러면 안내에 따라 내 PC에서 `rclone authorize "drive"`를 실행해 받은 토큰을 붙여넣게 됩니다.

```bash
deploy/backup.sh
```
구글 드라이브에 `narrative-tracker/backups/nt-날짜.db` 파일이 생기면 성공입니다.

## 6. 매일 자동 실행
```bash
crontab deploy/crontab && crontab -l
```
- 평일 16:30에 수집합니다. 오류가 있을 때만 텔레그램으로 경보가 옵니다.
- 매일 18:00에 백업합니다.
- 로그는 `data/logs/`에 쌓입니다.

다음 영업일 저녁에 아래 명령으로 `ok` 행이 생겼는지 확인합니다.
```bash
sqlite3 data/nt.db "select started_at, collector, stock_code, status, n_new from collector_runs order by id desc limit 12"
```
