# Ken's Game World 프로젝트 구조·아키텍처 계획 (PLAN-architecture-20261210)

> 본 문서는 [PRD-init-20261210](./PRD-init-20261210.md) **해야하는 작업 2**에 대한 산출물이다.
> 프로젝트명, 디렉토리 구조, 아키텍처, 기술 사항, GitHub 저장소 배포 절차를 정의한다.
>
> **구현하면서 달라진 점**은 [PLAN-game-20261211 3장](./PLAN-game-20261211.md#3-아키텍처-문서에서-달라지는-점)에 정리했다. 두 문서가 다르면 PLAN-game을 따른다.
>
> - 관련 문서: [GUIDE-setup-20261210](./GUIDE-setup-20261210.md) (사전 준비), [PRD-game-20261210](./PRD-game-20261210.md) (요구사항)

---

## 1. 네트워크 게임 기본 개념

네트워크 게임 개발 경험이 없다는 전제에서, 설계를 이해하는 데 필요한 개념만 정리한다.

| 개념 | 설명 | 이번 프로젝트에서 |
| --- | --- | --- |
| 클라이언트 / 서버 | 참가자의 브라우저(클라이언트)가 서버에 접속해 화면을 받고 입력을 보낸다 | 브라우저 ↔ Streamlit 앱 |
| 공유 상태 | 모든 참가자가 같은 판(보드)을 봐야 한다. 이 "진짜 판"을 한 곳에 둔다 | **Neon DB**가 유일한 원본 |
| 서버 권위(Server Authority) | 착수가 규칙에 맞는지, 누구 차례인지는 **서버가 판정**한다. 브라우저가 보낸 값을 그대로 믿지 않는다 | 착수 시 서버 코드가 검증 후 DB 반영 |
| 동기화 방식 | 상대가 둔 수를 내 화면에 반영하는 방법. **푸시**(WebSocket, 서버가 즉시 알려줌) 또는 **폴링**(내가 주기적으로 물어봄) | **폴링**(2~3초 간격) |
| 동시성 제어 | 두 사람이 거의 동시에 버튼을 눌러도 판이 깨지지 않아야 한다 | DB 트랜잭션 + 행 잠금 + 버전 번호 |
| 턴제 vs 실시간 | 턴제는 차례대로 한 수씩 진행(오목, 바둑, 카드). 실시간은 모두가 동시에 움직임(슈팅, 레이싱) | **턴제**만 대상 |

PRD 비기능 요구사항에서 "실시간 응답은 목표가 아니며 지연은 허용"한다고 했으므로, 구현이 가장 쉬운 **폴링 + 공용 DB** 방식을 채택한다.

---

## 2. 프로젝트 정의

### 2.1. 명칭

| 구분 | 값 | 비고 |
| --- | --- | --- |
| 서비스명 | **Ken's Game World** | 화면 타이틀, 참가자 안내용 |
| 코드명 / 패키지명 | `kgw` | Python 패키지, 로그 파일 접두사 |
| Neon 프로젝트 / DB명 | `ken's game world` / `neondb` | 게임 전용 Neon 프로젝트. DB는 기본 생성되는 `neondb` 사용 |
| GitHub 저장소 | `ken-im/ken-game-world` | `https://github.com/ken-im/ken-game-world.git` |
| 로컬 작업 폴더 | `D:\ken-im\ken-game-world` | |
| 배포 URL(예정) | `https://kens-game-world.streamlit.app` | Streamlit Cloud 사용자 지정 서브도메인. 사용 가능 여부는 배포 시 확인 |
| 첫 번째 게임 | 오목 (`game_key = "omok"`) | |

### 2.2. 기술 스택

FinSight(`ref/`)에서 검증된 스택을 그대로 사용해 학습 부담을 최소화한다.

| 영역 | 기술 | 버전(기준) | 선택 이유 |
| --- | --- | --- | --- |
| 언어 | Python | 3.12 | FinSight와 동일 |
| 패키지 관리 | uv | 최신 | FinSight와 동일 (`uv sync`, `uv.lock`) |
| 웹 UI / 앱 서버 | Streamlit | ≥ 1.40 | 화면·서버를 Python 하나로 작성. `st.fragment(run_every=...)`로 부분 자동 갱신 가능 |
| DB | Neon (PostgreSQL) | 무료 플랜 | 공유 게임 상태 저장소. FinSight와 동일 |
| ORM / 드라이버 | SQLAlchemy 2.x + psycopg 3 | | FinSight `src/db/database.py` 패턴 재사용 |
| 비밀번호 해시 | Python 표준 `hashlib.pbkdf2_hmac` | 표준 라이브러리 | 추가 의존성 없음 |
| 테스트 | pytest | | 게임 규칙(승패 판정) 단위 테스트 |
| 린트/포맷 | Ruff | | 선택 |
| 배포 | Streamlit Community Cloud | 무료 | FinSight와 동일, GitHub push 시 자동 재배포 |

### 2.3. 대안 검토 (채택하지 않음)

| 대안 | 내용 | 미채택 사유 |
| --- | --- | --- |
| FastAPI + WebSocket + HTML/JS | 진짜 실시간 푸시 구조 | 프런트엔드(JS)와 WebSocket 학습 필요. 무료 호스팅(Render 등)은 잠자기·제약이 커서 지금 단계에 과함 |
| Supabase / Firebase Realtime | DB 변경을 브라우저로 푸시 | 새 서비스 가입 필요, JS 클라이언트 필요. Neon을 이미 사용 중 |
| 게임 엔진(Godot, Phaser 등) | 그래픽 중심 게임 제작 | 오목 같은 보드게임에는 과함. 디자인은 비중요 요구사항 |

> **확장 경로**: 나중에 실시간 게임이 필요해지면, 게임 규칙 모듈(`kgw/games/*/rules.py`)과 DB 스키마는 그대로 두고 화면·통신 계층만 FastAPI + WebSocket으로 바꿀 수 있도록 **규칙과 화면을 분리**해 둔다(4.4절).

---

## 3. 디렉토리 구조

신규 저장소를 아래 구조로 구성한다.

```
ken-game-world/                     # 저장소 루트
├── streamlit_app.py                # Streamlit 진입점 (st.navigation 라우터)
├── kgw/                            # 애플리케이션 패키지
│   ├── __init__.py
│   ├── config.py                   # 폴링 주기, 보드 크기 등 상수
│   ├── logging_config.py           # 로깅 설정 (FinSight 패턴 재사용)
│   ├── db/
│   │   ├── database.py             # Neon 엔진/세션 (FinSight database.py 재사용)
│   │   └── models.py               # AppUser, GameRoom, RoomPlayer, GameMove ORM
│   ├── services/
│   │   ├── connection.py           # st.secrets → 환경변수 브리지, 엔진 캐시 (FinSight 재사용)
│   │   ├── auth.py                 # 로그인, 비밀번호 해시 검증, 세션 관리
│   │   ├── room_service.py         # 방 생성·입장·퇴장·목록 조회
│   │   └── game_service.py         # 착수 처리(트랜잭션), 상태 조회, 기권
│   ├── games/                      # 게임 플러그인 (게임 추가 시 여기에 폴더 추가)
│   │   ├── __init__.py             # 게임 레지스트리 (GAMES 딕셔너리)
│   │   ├── base.py                 # GameDefinition 인터페이스, MoveResult 등
│   │   └── omok/
│   │       ├── __init__.py
│   │       ├── rules.py            # 오목 규칙 (순수 Python, Streamlit 의존 없음)
│   │       └── view.py             # 오목 보드 렌더링 (Streamlit)
│   └── views/                      # 페이지
│       ├── login.py                # 로그인 + 별칭 입력
│       ├── lobby.py                # 게임 선택, 방 목록, 방 만들기, 내 진행 중 대국
│       ├── room.py                 # 대기실 + 대국 화면 (게임별 view 위임)
│       └── admin.py                # (선택) 사용자 관리
├── scripts/
│   ├── init_db.py                  # 테이블 생성 (멱등)
│   └── seed_users.py               # users.local.csv → app_user 등록/갱신 (멱등)
├── tests/
│   └── test_omok_rules.py          # 승리 판정·착수 검증 단위 테스트
├── docs/                           # PRD, PLAN, GUIDE 문서
├── ref/                            # FinSight 참고 소스 (gitignore, 로컬 전용)
├── .streamlit/
│   ├── config.toml                 # 테마 등 (커밋)
│   └── secrets.toml                # 로컬 비밀 정보 (gitignore)
├── .env.example                    # 환경변수 예시 (커밋)
├── .env                            # 로컬 환경변수 (gitignore)
├── .cursorrules                    # 프로젝트 공통 가이드라인 (ref에서 이관)
├── .gitignore
├── .python-version                 # 3.12
├── pyproject.toml
├── uv.lock
└── README.md
```

**구조 결정 사항**

- **진입점을 루트의 `streamlit_app.py`로 둔다.** Streamlit은 진입 스크립트의 폴더를 import 경로에 추가하므로, 루트에 두면 `from kgw.services import auth`처럼 바로 import할 수 있다. FinSight `dashboard/app.py`에 있던 `sys.path` 보정 코드가 필요 없어진다.
- **`games/*/rules.py`는 Streamlit을 import하지 않는다.** 규칙은 순수 함수로 작성해 pytest로 테스트하고, 나중에 다른 화면 기술로 바꿔도 재사용한다.
- FinSight에 있던 `src/collectors`, `finsight_lib` 등 데이터 수집 관련 구조는 가져오지 않는다.

---

## 4. 아키텍처

### 4.1. 전체 구성

```mermaid
flowchart LR
    subgraph Clients["참가자 브라우저"]
        A["플레이어 A"]
        B["플레이어 B"]
    end

    subgraph Cloud["Streamlit Community Cloud"]
        APP["streamlit_app.py<br/>views · services · games"]
    end

    DB[("Neon PostgreSQL<br/>app_user · game_room<br/>room_player · game_move")]
    GH["GitHub<br/>ken-im/ken-game-world"]

    A -- "HTTPS (화면/클릭)" --> APP
    B -- "HTTPS (화면/클릭)" --> APP
    APP -- "SQL (조회·착수 트랜잭션)" --> DB
    GH -- "push 시 자동 재배포" --> Cloud
```

- 참가자마다 Streamlit **세션**이 하나씩 생긴다. 세션끼리는 메모리를 공유하지 않는다고 보고, **모든 공유 정보는 DB에만 저장**한다.
- 같은 앱 프로세스 안의 전역 변수(`st.cache_resource` 등)로 게임 상태를 공유하는 방식은 사용하지 않는다. 앱이 재시작되면 사라지고, 재배포·잠자기 후 복구가 안 되기 때문이다. `st.cache_resource`는 DB 엔진 캐시에만 사용한다.

### 4.2. 계층 구조

| 계층 | 위치 | 역할 | Streamlit 의존 |
| --- | --- | --- | --- |
| View | `kgw/views/`, `kgw/games/*/view.py` | 화면 표시, 입력 수집, 폴링 | O |
| Service | `kgw/services/` | 인증, 방/대국 흐름, 트랜잭션 처리 | 일부(`connection`, `auth`의 세션) |
| Game Rules | `kgw/games/*/rules.py` | 착수 검증, 상태 변경, 승패 판정 | **X** |
| Data | `kgw/db/` | ORM 모델, 엔진/세션 | X |

### 4.3. 폴링 방식의 상태 동기화

```mermaid
sequenceDiagram
    participant A as 플레이어 A (흑)
    participant S as Streamlit 앱
    participant D as Neon DB
    participant B as 플레이어 B (백)

    A->>S: 교차점 (7,7) 클릭
    S->>D: BEGIN · game_room 행 잠금(FOR UPDATE)
    S->>S: 차례·버전·규칙 검증 (rules.py)
    S->>D: game_move INSERT · game_room UPDATE (version+1) · COMMIT
    S-->>A: 보드 갱신 (내 수 반영)
    loop 2~3초마다 (st.fragment run_every)
        B->>S: 자동 재실행
        S->>D: SELECT version FROM game_room
        alt version 변경됨
            S->>D: 상태(state) 조회
            S-->>B: 보드 갱신 + "내 차례" 표시
        end
    end
```

**구현 방침**

- 대국 화면의 보드 영역을 `@st.fragment(run_every="2s")`로 감싸, **화면 전체가 아닌 보드 영역만** 주기적으로 다시 그린다.
- 매 폴링마다 가벼운 쿼리(`SELECT version, status, current_seat`)만 실행하고, `version`이 바뀐 경우에만 보드 상태를 다시 읽는다.
- **DB 사용량 절감**: 대국 상태가 `FINISHED`/`ABORTED`이면 폴링을 멈춘다. 로비의 방 목록은 자동 갱신 대신 "새로고침" 버튼 또는 5~10초 주기로 둔다. 화면을 떠나면 해당 세션의 폴링도 멈추므로, 아무도 대국하지 않으면 Neon 컴퓨트는 자동 일시정지된다.
- 폴링 주기 등 상수는 `kgw/config.py`에서 관리한다.

| 상수 | 기본값 | 설명 |
| --- | --- | --- |
| `ROOM_POLL_SECONDS` | 2 | 대국/대기실 폴링 주기 |
| `LOBBY_POLL_SECONDS` | 10 | 로비 방 목록 갱신 주기 |
| `PRESENCE_TIMEOUT_SECONDS` | 60 | 이 시간 이상 응답 없으면 "접속 끊김"으로 표시 |

### 4.4. 게임 확장 구조 (플러그인)

새 게임은 `kgw/games/<game_key>/` 폴더에 규칙과 화면을 추가하고, 레지스트리에 한 줄 등록하면 로비에 나타나도록 한다.

```python
# kgw/games/base.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class MoveResult:
    state: dict[str, Any]          # 착수 반영 후 상태 (JSONB로 저장)
    next_seat: int | None          # 다음 차례 좌석, 종료 시 None
    finished: bool = False
    winner_seat: int | None = None # 무승부면 None
    reason: str | None = None      # "FIVE_IN_A_ROW", "BOARD_FULL" 등


class GameRules(Protocol):
    game_key: str
    display_name: str
    min_players: int
    max_players: int

    def initial_state(self) -> dict[str, Any]: ...
    def validate_move(self, state: dict[str, Any], seat: int, move: dict[str, Any]) -> str | None:
        """규칙 위반이면 사유 문자열, 정상이면 None."""
    def apply_move(self, state: dict[str, Any], seat: int, move: dict[str, Any]) -> MoveResult: ...


class GameView(Protocol):
    def render(self, room: "RoomSnapshot", my_seat: int | None) -> dict[str, Any] | None:
        """보드를 그리고, 사용자가 착수했으면 move를 반환한다."""
```

```python
# kgw/games/__init__.py
from kgw.games.omok import OmokRules, OmokView

GAMES = {
    "omok": (OmokRules(), OmokView()),
    # "tictactoe": (TicTacToeRules(), TicTacToeView()),  # 다음 게임 추가 예시
}
```

- 게임 상태(`state`)와 착수 내용(`move`)은 **게임마다 형식이 다르므로 JSONB**로 저장한다. 따라서 게임을 추가해도 DB 스키마를 바꿀 필요가 없다.
- 공통 흐름(차례 확인, 잠금, 버전 증가, 이력 저장)은 `game_service`가 처리하고, 게임별 차이는 `rules`/`view`에만 둔다.
- 규칙 객체는 필요한 경우 선택 훅을 더 가진다. 공통 코드는 `hasattr`로 확인하고, 없으면 기본 동작을 한다(`kgw/games/base.py`의 도우미 함수).

| 선택 훅 | 용도 | 처음 쓴 게임 |
| --- | --- | --- |
| `options`, `initial_state_with` | 방 만들기 옵션 | 벽바둑 Ⅱ |
| `auto_move`, `eliminate`, `out_seats` | 시간 초과 자동 진행, 다인전 중도 탈락 | 벽바둑 Ⅱ |
| `simultaneous_seats(state)` | 모두 함께 고르는 단계에서 아직 고르지 않은 좌석. 이 값이 있으면 `current_seat`는 `None`이고, 차례·버전 검사 없이 해당 좌석의 수를 받는다. 시간 초과 시 남은 좌석을 모두 자동 진행하며, 단계가 이어지는 동안 마감 시각은 그대로 둔다 | HIT/STAY |
| `progress_text(state)` | 플레이어 줄의 진행 표시(기본은 "N수") | HIT/STAY |

- 숨긴 정보(다른 사람의 카드, 덱)는 `view`가 좌석별로 걸러 낸 상태만 브라우저에 보낸다. DB의 `state`에는 전체가 저장된다.
- 게임 이미지는 `static/`에 두고 `enableStaticServing`으로 `app/static/...` 주소에서 내려받는다.

### 4.5. 오목 보드 렌더링

| 방식 | 내용 | 판단 |
| --- | --- | --- |
| **A. 버튼 격자 (1차 채택)** | `st.columns(15)` × 15행에 버튼 배치. 빈칸 `·`, 흑 `⚫`, 백 `⚪` | 추가 패키지 없음. 디자인은 비중요 요구사항이므로 충분 |
| B. 이미지 클릭 좌표 | 보드 이미지를 그리고 클릭 좌표를 받는 컴포넌트(`streamlit-image-coordinates`, 오픈 소스) 사용 | 보기 좋고 모바일에서도 격자 유지. **디자인 보완 단계**의 후보 |

> **알려진 제약**: Streamlit의 `st.columns`는 화면이 좁으면(모바일) 세로로 쌓인다. 1차 버전은 **PC 브라우저**를 대상으로 하고, 모바일 지원은 방식 B로 보완한다.

### 4.6. 동시성 제어

착수는 하나의 트랜잭션으로 처리한다.

```sql
BEGIN;
SELECT status, current_seat, version, state
  FROM game_room
 WHERE room_id = :room_id
   FOR UPDATE;                        -- 같은 방에 대한 동시 착수를 직렬화

-- 서버 검증: status = 'PLAYING', current_seat = 내 좌석,
--            version = 클라이언트가 보고 있던 version, rules.validate_move() 통과

INSERT INTO game_move (room_id, move_no, seat, payload) VALUES (...);
UPDATE game_room
   SET state = :new_state, current_seat = :next_seat,
       version = version + 1, updated_at = now()
 WHERE room_id = :room_id;
COMMIT;
```

- `version`이 다르면(그 사이 상대가 먼저 뒀거나 화면이 오래됨) 착수를 거부하고 "화면을 갱신했습니다"를 표시한다.
- `game_move`의 PK `(room_id, move_no)`가 중복 착수를 한 번 더 막는다.

### 4.7. 인증 및 세션

- FinSight `services/auth.py`의 `st.session_state` 기반 로그인 패턴을 확장한다(단일 공유 비밀번호 → 사용자별 아이디/비밀번호).
- 비밀번호는 `pbkdf2_hmac("sha256", password, salt, 200_000)`으로 해시해 `salt$hash` 형태로 저장한다.
- 로그인 성공 시 `st.session_state`에 `user_id`, `login_id`, `nickname`을 저장한다.
- **브라우저 새로고침 시 Streamlit 세션이 초기화되어 다시 로그인해야 한다.** 이를 허용하되, 대국 상태는 DB에 있으므로 재로그인 후 로비의 "진행 중인 내 대국"에서 바로 복귀할 수 있게 한다.

---

## 5. 데이터 모델

### 5.1. ERD

```mermaid
erDiagram
    app_user ||--o{ room_player : "참가"
    app_user ||--o{ game_room : "생성"
    game_room ||--|{ room_player : "좌석"
    game_room ||--o{ game_move : "착수 이력"

    app_user {
        bigint user_id PK
        varchar login_id UK
        varchar password_hash
        varchar default_nickname
        boolean is_active
        boolean is_admin
        timestamptz last_login_at
    }
    game_room {
        bigint room_id PK
        varchar game_key
        varchar title
        varchar status
        bigint created_by FK
        jsonb state
        smallint current_seat
        int version
        smallint winner_seat
        varchar result_reason
    }
    room_player {
        bigint room_id PK, FK
        smallint seat PK
        bigint user_id FK
        varchar nickname
        timestamptz last_seen_at
        timestamptz left_at
    }
    game_move {
        bigint room_id PK, FK
        int move_no PK
        smallint seat
        jsonb payload
        timestamptz created_at
    }
```

### 5.2. 테이블 정의

**`app_user` — 사전 등록 사용자**

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `user_id` | `BIGINT` | PK, 자동 채번 | 사용자 식별자 |
| `login_id` | `VARCHAR(30)` | NOT NULL, UNIQUE | 로그인 아이디 |
| `password_hash` | `VARCHAR(255)` | NOT NULL | `salt$hash` (PBKDF2-SHA256) |
| `default_nickname` | `VARCHAR(20)` | | 별칭 입력란 기본값(최근 사용 별칭) |
| `is_active` | `BOOLEAN` | NOT NULL, 기본 true | false면 로그인 불가 |
| `is_admin` | `BOOLEAN` | NOT NULL, 기본 false | 관리자 화면 접근 |
| `last_login_at` | `TIMESTAMPTZ` | | 최근 로그인 일시 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL | 등록/수정 일시 |

**`game_room` — 방(대국 단위)**

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `room_id` | `BIGINT` | PK, 자동 채번 | 방 식별자 |
| `game_key` | `VARCHAR(30)` | NOT NULL | 게임 종류 (`omok`) — 코드 레지스트리 키 |
| `title` | `VARCHAR(50)` | NOT NULL | 방 제목 |
| `status` | `VARCHAR(10)` | NOT NULL | `WAITING` / `PLAYING` / `FINISHED` / `ABORTED` |
| `created_by` | `BIGINT` | FK → `app_user` | 방장 |
| `state` | `JSONB` | NOT NULL | 게임별 현재 상태 (오목: 보드 배열) |
| `current_seat` | `SMALLINT` | | 현재 차례 좌석 (0=흑, 1=백) |
| `version` | `INTEGER` | NOT NULL, 기본 0 | 상태 변경 시 +1 (폴링·낙관적 검증용) |
| `winner_seat` | `SMALLINT` | | 승자 좌석, 무승부/미종료는 NULL |
| `result_reason` | `VARCHAR(30)` | | `FIVE_IN_A_ROW`, `RESIGN`, `BOARD_FULL`, `OPPONENT_LEFT` |
| `created_at` / `started_at` / `finished_at` / `updated_at` | `TIMESTAMPTZ` | | 일시 |

- 인덱스: `(status, game_key)` — 로비의 대기 중인 방 목록 조회용.

**`room_player` — 방 참가자(좌석)**

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `room_id` | `BIGINT` | PK, FK → `game_room` | |
| `seat` | `SMALLINT` | PK | 좌석 번호 (오목: 0=흑, 1=백) |
| `user_id` | `BIGINT` | FK → `app_user`, UNIQUE(`room_id`, `user_id`) | 같은 방에 중복 입장 방지 |
| `nickname` | `VARCHAR(20)` | NOT NULL | 입장 시점 별칭 (기록 보존용) |
| `joined_at` | `TIMESTAMPTZ` | NOT NULL | 입장 일시 |
| `last_seen_at` | `TIMESTAMPTZ` | | 폴링 시 갱신 (접속 상태 표시) |
| `left_at` | `TIMESTAMPTZ` | | 퇴장 일시 |

**`game_move` — 착수 이력**

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `room_id` | `BIGINT` | PK, FK → `game_room` | |
| `move_no` | `INTEGER` | PK | 1부터 순번 |
| `seat` | `SMALLINT` | NOT NULL | 착수한 좌석 |
| `payload` | `JSONB` | NOT NULL | 게임별 착수 내용 (오목: `{"x": 7, "y": 7}`) |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | 착수 일시 |

> 스키마 생성은 FinSight와 동일하게 `Base.metadata.create_all()` 기반 `scripts/init_db.py`로 처리한다(Alembic 미도입). 이후 변경은 FinSight `migrate_v2.py`처럼 1회성 `ALTER TABLE ... IF NOT EXISTS` 스크립트로 처리한다.

---

## 6. 개발 및 배포 절차

### 6.1. 프로젝트 초기화 (로컬)

로컬 작업 폴더는 `D:\ken-im\ken-game-world`이며, 저장소 생성·클론과 문서(`docs/`)·참고 자료(`ref/`) 이관 후 첫 커밋까지 완료된 상태에서 시작한다.

- `ref/`는 `.gitignore`에 등록되어 있어 커밋되지 않는다. 필요한 패턴(`database.py`, `connection.py`, `auth.py`, `.cursorrules`)은 신규 구조로 **복사 후 수정**한다.

```powershell
cd D:\ken-im\ken-game-world

# 1) uv 프로젝트 초기화 (앱 프로젝트이므로 패키지 빌드 없음)
uv init --bare --python 3.12
uv python pin 3.12

# 2) 의존성 추가
uv add streamlit sqlalchemy "psycopg[binary]" python-dotenv
uv add --dev pytest ruff

# 3) 로컬 비밀 정보 작성 (커밋 금지)
#    .env                      → DATABASE_URL=...
#    .streamlit/secrets.toml   → DATABASE_URL = "..."

# 4) 테이블 생성 및 사용자 등록
uv run python -m scripts.init_db
uv run python -m scripts.seed_users --file users.local.csv

# 5) 로컬 실행
uv run streamlit run streamlit_app.py
```

`pyproject.toml`에는 FinSight와 동일하게 아래 설정을 둔다.

```toml
[tool.uv]
package = false
```

`.gitignore`에는 아래 항목이 포함되어 있어야 한다(첫 커밋에 반영됨).

```gitignore
.env
.streamlit/secrets.toml
users.local.csv
logs/
ref/
```

### 6.2. GitHub 반영

```powershell
git add .
git commit -m "[Feat] Ken's Game World 초기 구조 및 오목 MVP"
git push origin main
```

- 1인 개발이므로 작업 브랜치·Pull Request 없이 **`main`에 직접 커밋하고 push**한다.
- Streamlit Cloud는 **`main` 브랜치**를 배포하므로, push 시점이 곧 배포 시점이다. push 전에 로컬에서 실행·테스트(`uv run pytest`)를 먼저 확인한다.

### 6.3. Streamlit Community Cloud 배포

1. `uv.lock`이 저장소에 커밋되어 있는지 확인한다. Streamlit Cloud는 `uv.lock`을 먼저 찾아 사용하므로 `requirements.txt`는 만들지 않는다.

2. https://share.streamlit.io → **Create app** → **Deploy a public app from GitHub**
3. 입력값

   | 항목 | 값 |
   | --- | --- |
   | Repository | `ken-im/ken-game-world` |
   | Branch | `main` |
   | Main file path | `streamlit_app.py` |
   | App URL | `kens-game-world` (사용 가능 여부 확인) |

4. **Advanced settings**
   - Python version: `3.12`
   - Secrets:

     ```toml
     DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST/neondb?sslmode=require"
     ```

5. **Deploy** → 빌드 로그에서 오류 없이 기동되는지 확인
6. 이후에는 `main`에 push할 때마다 자동 재배포된다. Secrets 변경은 앱 **Settings → Secrets**에서 한다.

### 6.4. 배포 후 점검 (Smoke Test)

| 순번 | 확인 항목 | 기대 결과 |
| --- | --- | --- |
| 1 | 배포 URL 접속 | 로그인 화면 표시 |
| 2 | 브라우저 A: 사용자1 로그인 → 오목 방 만들기 | 대기실 표시 |
| 3 | 브라우저 B(시크릿 창): 사용자2 로그인 → 방 입장 | 양쪽 모두 대국 시작 |
| 4 | 교대로 착수 | 상대 화면에 3초 이내 반영 |
| 5 | 차례가 아닐 때 클릭 | 착수 거부 |
| 6 | 5목 완성 | 양쪽 모두 승패 표시, 폴링 중지 |
| 7 | 대국 중 새로고침 → 재로그인 | "진행 중인 내 대국"에서 복귀 |

### 6.5. 운영 절차

- **게임 모임 전**: 배포 URL에 먼저 접속해 앱을 깨운다(잠자기 상태일 수 있음). 첫 로그인 시 Neon 콜드 스타트로 수 초 걸릴 수 있다.
- **참가자 추가**: `users.local.csv`에 추가 → `uv run python -m scripts.seed_users --file users.local.csv` (멱등, 기존 사용자는 비밀번호만 갱신 옵션 제공).
- **장애 확인**: Streamlit Cloud 앱 화면 우측 하단 **Manage app → Logs**, Neon Console의 **Monitoring**.

---

## 7. 개발 단계 (마일스톤)

모든 단계는 `main`에 직접 커밋한다. 단계마다 완료 기준을 확인한 뒤 push한다.

| 단계 | 내용 | 완료 기준 |
| --- | --- | --- |
| M0 | uv 초기화, DB 연결, `init_db` | 로컬에서 빈 화면 기동, 테이블 생성 |
| M1 | 로그인 + 별칭, `seed_users` | 사전 등록 계정으로 로그인 |
| M2 | `games/base.py`, 오목 규칙 + pytest | 승리/금지 착수 테스트 통과 |
| M3 | 로비, 방 생성/입장, 대기실, 폴링 | 두 브라우저에서 같은 방 입장 |
| M4 | 착수 트랜잭션, 보드 렌더링, 승패/기권 | 6.4 Smoke Test 1~6 통과 |
| M5 | Streamlit Cloud 배포 | 배포 URL에서 6.4 전체 통과 |
| 이후 | 관리자 화면, 디자인 보완, 두 번째 게임 | [PRD-game 6장](./PRD-game-20261210.md#6-로드맵) |
