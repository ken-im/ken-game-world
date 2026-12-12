# Ken's Game World

웹브라우저로 접속해 함께 즐기는 턴제 네트워크 게임.

## 게임

### 공통 기능

- 미리 등록한 아이디와 비밀번호로 로그인한다. 가입 화면은 없다
- 로비에서 게임을 고르고 방을 만들거나 입장한다
- 상대 접속이 끊기면 표시되고, 오래 돌아오지 않으면 승리를 선언할 수 있다

### 오목

- 15×15, 자유룰(5개 이상이면 승리, 금수 없음)
- 방 만들기에서 착수 시간 제한(10초, 30초, 1분). 시간이 지나면 그 차례의 기권
- 무르기: 둔 사람이 요청하고 상대가 수락하면 마지막 한 수를 물린다
- 기권, 재대국

### 벽바둑 Ⅱ

- 방 만들기에서 2인, 3인, 4인을 고른다. 2·3인은 7×7, 4인은 9×9
- 말을 옮기고 벽을 세워 영역을 나눈다. 내 말만 있는 영역의 칸 수로 순위를 매긴다
- 방 옵션: 차례 시간(없음/30/60/90초, 초과 시 자동으로 둠), 선 플레이어(추첨/방장), 벽 부수기
- 3·4인전은 기권하거나 접속이 끊긴 사람만 빠지고 나머지가 계속한다

### HIT/STAY

- 2~6인. 칩 30개로 시작해, 주사위로 정한 한계 숫자(5~12)를 넘지 않으면서 카드 합이 가장 큰 사람이 팟을 가져간다
- 라운드마다 카드 3장을 받고, 1장을 모두 동시에 공개한 뒤 1차 베팅 → HIT/STAY → 2차 베팅 → 결과 순서로 진행한다
- 칩을 모두 잃으면 탈락하고, 마지막 1인이 우승한다
- 방 옵션: 차례 시간(없음/30/60/90초, 초과 시 자동 진행), 덱(기본 / -1 카드 1장을 -3 카드로)

## 참가 계정

| 아이디 | 별칭 |
| --- | --- |
| user1 | 준 |
| user2 | Seo |
| user3 | 사용자3 |
| user5 | 사용자5 |
| user6 | 사용자6 |
| user7 | 사용자7 |
| user8 | 사용자8 |
| user9 | 사용자9 |

`ken`은 목록에서 빼 두었다. 계정 상태는 `uv run python -m scripts.manage_user disable|enable|reset-password <아이디>`로 바꾼다.

## 실행

`.env.example`을 복사해 `.env`를 만들고 `DATABASE_URL`을 채운다.

```powershell
uv sync
uv run python -m scripts.init_db                             # 테이블 생성 (최초 1회)
uv run python -m scripts.seed_users --file users.local.csv   # 참가자 계정 등록
uv run streamlit run streamlit_app.py
```

테스트는 로컬 임시 DB를 쓴다. `uv run pytest`

## 개발

| 영역 | 기술 |
| --- | --- |
| 언어 / 패키지 | Python 3.12, uv |
| 화면 | Streamlit |
| DB | Neon (PostgreSQL), SQLAlchemy, psycopg |
| 배포 | Streamlit Community Cloud. `main`에 push하면 다시 배포된다 |

게임을 추가할 때는 `kgw/games/<게임>/`에 규칙(`rules.py`)과 화면(`view.py`)을 만들고 [registry.py](kgw/games/registry.py)의 `GAMES`에 넣는다. 본보기는 [오목](kgw/games/omok/)이다. DB 테이블은 게임을 늘릴 때 바꾸지 않는다. 모두가 함께 고르는 단계가 있는 게임은 규칙에 `simultaneous_seats`를, 숨긴 정보가 있는 게임은 화면에 보낼 상태만 고르는 함수를 둔다([HIT/STAY](kgw/games/hitstay/) 참고). 게임 이미지는 `static/`에 두면 `app/static/...` 주소로 내려간다.

패키지를 더하면 `uv add`로 `pyproject.toml`과 `uv.lock`을 함께 커밋한다. 새 테이블은 `uv run python -m scripts.init_db`, 기존 테이블의 열은 Neon에서 `ALTER TABLE`한다. `init_db`는 이미 있는 테이블을 고치지 않는다.

로컬 앱도 `.env`의 운영 DB를 쓴다. 시험한 방은 끝내거나 나가고, 진행 중인 대국이 있을 때는 push하지 않는다. `.env`, `users.local.csv`는 커밋하지 않는다.

## 변경 이력

새 게임을 넣거나 규칙을 크게 바꿀 때만 적는다.

| 날짜 | 내용 |
| --- | --- |
| 2026-12-11 | 오목 |
| 2026-12-11 | 벽바둑 Ⅱ (2·3·4인) |
| 2026-12-12 | 오목 무르기, 착수 시간 제한 |
| 2026-12-12 | HIT/STAY (2~6인), 동시 행동 차례 |
