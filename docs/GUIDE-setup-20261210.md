# Ken's Game World 사전 준비 가이드 (GUIDE-setup-20261210)

> 본 문서는 [PRD-init-20261210](./PRD-init-20261210.md) **해야하는 작업 1**에 대한 산출물이다.
> 네트워크 게임 개발을 시작하기 전에 개발자가 **가입·설치·준비**해야 할 항목을 절차 순서대로 정리한다.
>
> - 관련 문서: [PLAN-architecture-20261210](./PLAN-architecture-20261210.md) (구조·아키텍처·배포), [PRD-game-20261210](./PRD-game-20261210.md) (요구사항)

---

## 1. 준비 원칙

- **이미 쓰고 있는 것을 최대한 재사용한다.** GitHub, Neon(PostgreSQL), Streamlit Community Cloud, uv, Cursor는 FinSight(`ref/`)에서 이미 사용 중이므로 새로 가입할 서비스는 사실상 없다.
- **모두 무료 또는 오픈 소스**로 구성한다. 별도의 게임 서버, WebSocket 호스팅, 유료 실시간 서비스(Firebase 등)는 사용하지 않는다.
- 네트워크 게임이라고 해서 특별한 게임 엔진이 필요한 것은 아니다. 이번 게임은 **턴제(차례대로 두는) 게임**이므로 "웹 화면 + 공용 DB"만으로 구현할 수 있다. 개념 설명은 [PLAN-architecture 1장](./PLAN-architecture-20261210.md#1-네트워크-게임-기본-개념) 참고.

### 1.1. 준비 항목 요약

| 순번 | 항목 | 구분 | 비용 | 현재 상태(추정) |
| --- | --- | --- | --- | --- |
| 1 | Git for Windows | 설치 | 무료(오픈 소스) | 설치됨 |
| 2 | GitHub 계정 · 저장소 접근 확인 | 가입/확인 | 무료 | 생성 완료 (`ken-im/ken-game-world`) |
| 3 | uv + Python 3.12 | 설치 | 무료(오픈 소스) | FinSight에서 사용 |
| 4 | Cursor (에디터) | 설치 | 무료 플랜 가능 | 사용 중 |
| 5 | Neon DB: 게임용 데이터베이스 생성 | 설정 | 무료 플랜 | 계정 보유, **신규 DB 생성 필요** |
| 6 | Streamlit Community Cloud | 확인 | 무료 | 계정 보유, **신규 앱은 배포 단계에서 생성** |
| 7 | 테스트용 브라우저 2개 이상 | 준비 | 무료 | Chrome + Edge 등 |
| 8 | 참가자 계정 목록 | 준비 | - | **작성 필요** |
| 9 | (선택) DBeaver Community | 설치 | 무료(오픈 소스) | 선택 |

---

## 2. 개발 PC 준비 (Windows 기준)

### 2.1. Git 설치 및 설정

1. 설치 여부 확인

   ```powershell
   git --version
   ```

2. 없으면 설치 (Git for Windows, 오픈 소스)

   ```powershell
   winget install --id Git.Git -e
   ```

3. 사용자 정보 설정 (커밋 작성자 표시용, 최초 1회)

   ```powershell
   git config --global user.name "ken-im"
   git config --global user.email "<GitHub에 등록한 이메일>"
   git config --global core.autocrlf true
   ```

4. GitHub 인증은 Git for Windows에 포함된 **Git Credential Manager**가 처리한다. 첫 `git push` 시 브라우저 로그인 창이 뜨면 승인하면 된다(별도 토큰 발급 불필요).

### 2.2. uv 및 Python 설치

FinSight와 동일하게 **uv**로 Python 버전·가상환경·패키지를 모두 관리한다.

1. 설치 여부 확인

   ```powershell
   uv --version
   ```

2. 없으면 설치 (둘 중 하나)

   ```powershell
   winget install --id astral-sh.uv -e
   # 또는
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

3. Python 3.12 설치 (uv가 관리하는 Python, 시스템 Python과 충돌 없음)

   ```powershell
   uv python install 3.12
   uv python list
   ```

### 2.3. 에디터 (Cursor)

- 이미 사용 중인 Cursor를 그대로 쓴다.
- 권장 확장: **Python**, **Ruff**(오픈 소스 린터/포매터), **Markdown Preview** 기본 기능.
- 프로젝트 공통 규칙은 FinSight의 `ref/.cursorrules`를 신규 프로젝트 루트로 옮겨 재사용한다(Type Hint 필수, `logging` 사용, 브랜치/커밋 접두사 등). Pandas 관련 규칙은 이번 프로젝트에서는 해당 사항이 적다.

---

## 3. 클라우드 서비스 준비

### 3.1. GitHub 저장소 확인

게임 전용 신규 저장소 **`ken-im/ken-game-world`**를 사용한다.

1. https://github.com/ken-im/ken-game-world 접속, 본인 계정에 쓰기 권한이 있는지 확인한다.
2. 로컬 클론 위치는 `D:\ken-im\ken-game-world`이며, SSH 주소(`git@github.com:ken-im/ken-game-world.git`)로 클론되어 있다. SSH 키가 GitHub 계정에 등록되어 있어야 push할 수 있다.

   ```powershell
   ssh -T git@github.com   # "Hi ken-im! You've successfully authenticated" 확인
   ```

3. 저장소 가시성(Public/Private)을 확인한다. 둘 다 Streamlit Community Cloud 배포가 가능하다. 단, **비밀번호·DB 연결 문자열은 어떤 경우에도 커밋하지 않는다**(Secrets로만 관리).

### 3.2. Neon DB — 게임용 데이터베이스 생성

FinSight의 데이터와 섞이지 않도록 **게임 전용 데이터베이스**를 만든다. 두 가지 방법 중 하나를 선택한다.

| 방법 | 장점 | 단점 |
| --- | --- | --- |
| **A. 새 Neon 프로젝트 생성 (권장)** | 리전을 앱 서버와 가깝게 고를 수 있음. FinSight와 컴퓨트 사용량이 분리됨 | 무료 플랜 프로젝트 개수 한도 확인 필요 |
| B. 기존 프로젝트에 새 데이터베이스 추가 | 가장 간단 | 기존 리전(예: Singapore)을 그대로 사용. 컴퓨트 사용량을 FinSight와 공유 |

> **리전 선택 팁**: Streamlit Community Cloud 앱 서버는 미국에 있다. 게임 화면은 2~3초마다 DB를 조회(폴링)하므로, 앱 서버와 DB가 가까울수록 응답이 빠르다. 방법 A라면 **AWS US East (N. Virginia)** 리전을 권장한다. 지연이 크지 않은 게임이므로 방법 B도 사용에는 지장이 없다.

**절차 (방법 A 기준)**

1. https://console.neon.tech 로그인
2. **New Project** → 이름 `kgw` → PostgreSQL 버전 기본값 → 리전 `AWS US East (N. Virginia)` → 생성
3. 기본 데이터베이스명을 `kgw`로 지정(또는 기본 `neondb` 사용)
4. 대시보드의 **Connect** 버튼 → 연결 문자열 복사
5. 연결 문자열 형식을 FinSight와 동일하게 맞춘다(드라이버는 코드에서 자동 보정되지만 명시를 권장).

   ```
   postgresql+psycopg://USER:PASSWORD@ep-xxxx.us-east-1.aws.neon.tech/kgw?sslmode=require
   ```

6. 이 값을 이후 로컬 `.env`, `.streamlit/secrets.toml`, Streamlit Cloud Secrets에 `DATABASE_URL`로 등록한다.

**절차 (방법 B)**: 기존 프로젝트 → **Databases → New Database** → 이름 `kgw` → 연결 문자열의 DB명만 `kgw`로 바꿔 사용.

**무료 플랜 유의사항**

- 일정 시간(기본 5분) 접속이 없으면 컴퓨트가 **자동 일시정지**되고, 다음 접속 시 1~수 초의 **콜드 스타트**가 생긴다. FinSight의 `pool_pre_ping`·재시도 로직을 그대로 재사용해 대응한다.
- 무료 플랜에는 **월 컴퓨트 사용 시간 한도**가 있다. 대국 중에는 폴링 때문에 컴퓨트가 계속 깨어 있으므로, 대국이 없을 때는 폴링을 멈추도록 설계한다([PLAN-architecture 4.3](./PLAN-architecture-20261210.md#43-폴링-방식의-상태-동기화)). 최신 한도는 Neon 요금제 페이지에서 확인한다.

### 3.3. Streamlit Community Cloud 확인

1. https://share.streamlit.io 로그인 (GitHub 계정 연동 상태 확인)
2. 우측 상단 계정 설정에서 GitHub 권한에 `ken-im/ken-game-world` 저장소 접근이 포함되어 있는지 확인한다. Private 저장소라면 private repo 접근 권한 승인이 필요하다.
3. 앱 생성은 코드가 준비된 뒤 [PLAN-architecture 6.3](./PLAN-architecture-20261210.md#63-streamlit-community-cloud-배포)에서 진행한다. 이때 **사용자 지정 URL**(예: `kens-game-world.streamlit.app`)을 지정할 수 있다.

**무료 플랜 유의사항**

- 일정 기간 방문이 없으면 앱이 **잠자기(sleep)** 상태가 된다. 첫 방문자가 "앱 깨우기" 버튼을 눌러야 하므로, 게임 모임 전에 개발자가 먼저 한 번 접속해 두는 것을 운영 절차로 삼는다.
- 앱 리소스(메모리 등)가 제한적이므로 동시 접속은 소규모(수십 명 이하)를 전제로 한다.

---

## 4. 테스트 환경 준비

네트워크 게임은 **최소 2명이 동시에 접속한 상태**로 테스트해야 한다. 혼자서도 다음 방법으로 재현할 수 있다.

| 방법 | 설명 |
| --- | --- |
| 서로 다른 브라우저 | Chrome에서 사용자 A, Edge에서 사용자 B로 로그인 |
| 시크릿(InPrivate) 창 | 같은 브라우저라도 일반 창과 시크릿 창은 세션이 분리됨 |
| 같은 Wi-Fi의 휴대폰/다른 PC | 로컬 서버를 내부망에 공개해 실제 다른 기기에서 접속 |

**내부망(같은 Wi-Fi) 테스트 절차**

1. 로컬 서버를 모든 네트워크 인터페이스에 바인딩하여 실행

   ```powershell
   uv run streamlit run streamlit_app.py --server.address 0.0.0.0
   ```

2. Windows 방화벽 허용 팝업이 뜨면 **개인 네트워크** 허용
3. PC의 내부 IP 확인 후 다른 기기에서 `http://<내부IP>:8501` 접속

   ```powershell
   ipconfig | Select-String IPv4
   ```

---

## 5. 운영 데이터 준비

### 5.1. 참가자 계정 목록

가입 기능이 없으므로 **사전 등록용 계정 목록**을 미리 작성한다. 이 파일은 저장소에 커밋하지 않는다(`.gitignore` 등록 대상).

- 파일 위치(예시): `users.local.csv`
- 형식:

  ```csv
  login_id,password,nickname
  ken,********,켄
  player01,********,플레이어1
  player02,********,플레이어2
  ```

- `password`는 평문으로 작성하지만, 시드 스크립트가 DB에 넣을 때 **해시로 변환**하여 저장한다(평문은 DB에 남지 않음).
- 참가자에게는 **접속 URL + 아이디 + 초기 비밀번호**를 개별 전달한다(메신저 1:1 등).

### 5.2. 비밀 정보(Secrets) 목록

| 키 | 용도 | 등록 위치 |
| --- | --- | --- |
| `DATABASE_URL` | Neon 연결 문자열 | 로컬 `.env`, 로컬 `.streamlit/secrets.toml`, Streamlit Cloud Secrets |
| `ADMIN_LOGIN_IDS` | (선택) 관리자 권한 아이디 목록 | 위와 동일 |

> 로컬 `.env`, `.streamlit/secrets.toml`, `users.local.csv`는 반드시 `.gitignore`에 포함한다.
> 참고: `ref/` 폴더에는 FinSight의 실제 `.env`·`secrets.toml`이 들어 있으므로 이미 `.gitignore`에 등록해 두었다.

---

## 6. (선택) 보조 도구

| 도구 | 용도 | 비고 |
| --- | --- | --- |
| Neon Console SQL Editor | 테이블·데이터 직접 조회 | 웹에서 바로 사용, 설치 불필요 |
| DBeaver Community | 데스크톱 DB 클라이언트 | 오픈 소스, `winget install dbeaver.dbeaver` |
| GitHub Desktop | Git GUI | 명령어가 익숙하지 않을 때 |

---

## 7. 준비 완료 체크리스트

- [ ] `git --version`, `uv --version`, `uv python list`(3.12 포함) 정상 출력
- [ ] `ken-im/ken-game-world` 저장소 쓰기 권한 및 SSH 인증(`ssh -T git@github.com`) 확인
- [ ] Neon 게임용 DB 생성, 연결 문자열 확보
- [ ] Streamlit Community Cloud 로그인 및 저장소 접근 권한 확인
- [ ] 테스트용 브라우저 2개(또는 시크릿 창) 준비
- [ ] 참가자 계정 목록(`users.local.csv`) 초안 작성
