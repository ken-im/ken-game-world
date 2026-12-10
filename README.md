# Ken's Game World

웹브라우저로 접속해 함께 즐기는 턴제 네트워크 게임 플랫폼. 첫 번째 게임은 **오목**이다.

> 현재 **사전 조사 단계**이며, 코드는 아직 작성되지 않았다.

## 문서

| 문서 | 내용 |
| --- | --- |
| [PRD-init-20261210](docs/PRD-init-20261210.md) | 사전 조사 착수 PRD (해야하는 작업 정의) |
| [GUIDE-setup-20261210](docs/GUIDE-setup-20261210.md) | 사전 준비: 설치·가입·Neon DB·Streamlit Cloud·테스트 환경 |
| [PLAN-architecture-20261210](docs/PLAN-architecture-20261210.md) | 프로젝트 구조, 아키텍처, 데이터 모델, 개발·배포 절차, 마일스톤 |
| [PRD-game-20261210](docs/PRD-game-20261210.md) | 기능·비기능 요구사항, 오목 규칙, 인수 기준, 로드맵 |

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
- 오목 1:1 대국 (15×15, 자유룰), 기권, 결과 표시
- 게임을 계속 추가할 수 있는 플러그인 구조

## 참고

- `ref/`: 기존 FinSight 프로젝트 소스(설계·코드 패턴 참고용). `.gitignore`로 제외되어 저장소에는 포함되지 않는다.
