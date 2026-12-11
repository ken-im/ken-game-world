# Ken's Game World

웹브라우저로 접속해 함께 즐기는 턴제 네트워크 게임 플랫폼. 첫 번째 게임은 **오목**이다.

> 1차 버전 구현 완료, 배포 준비 중.

## 문서

| 문서 | 내용 |
| --- | --- |
| [PRD-init-20261210](docs/PRD-init-20261210.md) | 사전 조사 착수 PRD (해야하는 작업 정의) |
| [GUIDE-setup-20261210](docs/GUIDE-setup-20261210.md) | 사전 준비: 설치·가입·Neon DB·Streamlit Cloud·테스트 환경 |
| [PLAN-architecture-20261210](docs/PLAN-architecture-20261210.md) | 프로젝트 구조, 아키텍처, 데이터 모델, 개발·배포 절차, 마일스톤 |
| [PRD-game-20261210](docs/PRD-game-20261210.md) | 기능·비기능 요구사항, 오목 규칙, 인수 기준, 로드맵 |
| [PLAN-game-20261211](docs/PLAN-game-20261211.md) | 1차 버전 구현 계획, 상세 설계, 테스트 |

## 기술 스택

| 영역 | 기술 |
| --- | --- |
| 언어 / 패키지 관리 | Python 3.12, uv |
| 웹 UI / 앱 서버 | Streamlit |
| DB | Neon (PostgreSQL), SQLAlchemy 2.x + psycopg 3 |
| 배포 | Streamlit Community Cloud |

## 기능 범위 (1차 버전)

- 사전 등록된 아이디/비밀번호 로그인 + 별칭 입력 (가입 기능 없음)
- 게임 선택 로비, 방 만들기/입장
- 오목 1:1 대국 (15×15, 자유룰), 기권, 재대국, 결과 표시
- 벽바둑 Ⅱ 2·3·4인전 (데블스 플랜 영역 게임): 방 옵션(차례별 시간 제한, 선 플레이어 추첨, 벽 부수기), 3·4인전은 기권·접속 끊김 시 그 사람만 빠지고 계속, 전체 순위 표시
- 상대 접속 끊김 표시와 승리 선언
- 게임을 계속 추가할 수 있는 플러그인 구조

## 실행

`.env.example`을 복사해 `.env`를 만들고 `DATABASE_URL`을 채운 뒤 실행한다.

```powershell
uv sync
uv run python -m scripts.init_db                                  # 테이블 생성 (최초 1회)
uv run python -m scripts.seed_users --file users.local.csv        # 참가자 계정 등록
uv run streamlit run streamlit_app.py                             # 앱 실행
uv run pytest                                                     # 테스트 (로컬 임시 DB 사용)
```

계정 관리: `uv run python -m scripts.manage_user disable|enable|reset-password <아이디>`

## 참가 계정

로그인할 수 있는 계정이다. `ken`은 제외했다.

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

## 수정 후 배포

`main`에 push하면 Streamlit Cloud가 자동으로 다시 배포한다. 진행 중인 대국은 DB에 남지만 접속이 끊길 수 있으므로, **게임 모임 시간에는 push하지 않는다.** 최초 배포는 [PLAN-architecture 6.3](docs/PLAN-architecture-20261210.md#63-streamlit-community-cloud-배포)을 따른다.

### 1. 수정

게임을 추가할 때는 아래 파일만 만들거나 고치면 로비에 자동으로 나타난다. DB는 바꾸지 않아도 된다.

| 파일 | 할 일 |
| --- | --- |
| `kgw/games/<게임>/__init__.py` | 빈 파일로 만든다. |
| `kgw/games/<게임>/rules.py` | 게임 규칙. [base.py](kgw/games/base.py)의 `GameRules`를 구현한다. |
| `kgw/games/<게임>/view.py` | 게임 화면. `render(snapshot, my_seat, on_move)` 함수를 만든다. |
| [kgw/games/registry.py](kgw/games/registry.py) | `GAMES`에 한 줄 추가한다. |
| `tests/test_<게임>_rules.py` | 승패 판정 등 규칙 테스트를 만든다. |

[kgw/games/omok/](kgw/games/omok/)를 본보기로 삼는다.

다음을 바꿨다면 추가 작업이 필요하다.

| 바꾼 것 | push 전에 할 일 |
| --- | --- |
| 패키지 | `uv add <패키지>`로 설치하고 `pyproject.toml`과 `uv.lock`을 함께 커밋한다. |
| DB 테이블 추가 | `uv run python -m scripts.init_db`를 실행한다. |
| 기존 DB 테이블의 열 | Neon SQL Editor에서 `ALTER TABLE`을 실행한다. `init_db`는 이미 있는 테이블을 바꾸지 않는다. |
| Secrets | Streamlit Cloud 앱의 **Settings → Secrets**에서 바꾼다. |

### 2. 로컬 확인

```powershell
uv run ruff check .
uv run pytest
uv run streamlit run streamlit_app.py
```

앱을 실행한 뒤 일반 창과 시크릿 창에서 서로 다른 계정으로 로그인해 한 판을 끝까지 둔다.

> 로컬 앱도 `.env`의 **운영 DB**를 사용한다. 새 게임의 방을 열어 둔 채 나오면, 그 게임이 아직 없는 배포 앱에서 해당 계정의 로비에 오류가 난다. 시험한 방은 반드시 대국을 끝내거나 나간다.

### 3. 커밋과 push

```powershell
git status                              # 비밀번호 파일이 포함되지 않았는지 확인
git add .
git commit -m "[Feat] 게임 추가"
git push
```

### 4. 배포 확인

1. https://share.streamlit.io 에서 앱을 열고, 우측 하단 **Manage app**의 로그에 오류가 없는지 본다.
2. 수정한 내용이 보이지 않거나 `ImportError`가 나면 **Manage app → ⋮ → Reboot app**을 누른다.
3. 두 계정으로 로그인해 한 판을 둔다.

### 5. 문제가 생기면 되돌리기

마지막 커밋을 취소하고 다시 배포한다.

```powershell
git revert --no-edit HEAD
git push
```

## 참고

- `ref/`: 기존 FinSight 프로젝트 소스(설계·코드 패턴 참고용). `.gitignore`로 제외되어 저장소에는 포함되지 않는다.
