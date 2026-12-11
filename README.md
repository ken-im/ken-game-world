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

## 참고

- `ref/`: 기존 FinSight 프로젝트 소스(설계·코드 패턴 참고용). `.gitignore`로 제외되어 저장소에는 포함되지 않는다.
