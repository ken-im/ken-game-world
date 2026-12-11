"""주기, 제한 시간, 크기 등 상수. 시간 단위는 모두 초."""

from __future__ import annotations

# 자동 갱신 주기
LOBBY_POLL_SECONDS = 10
ROOM_POLL_SECONDS = 2
RESULT_POLL_SECONDS = 5

# 조작이나 변화가 이 시간 동안 없으면 자동 갱신을 멈춘다 (Neon 무료 사용량 절약)
LOBBY_IDLE_SECONDS = 5 * 60
WAITING_IDLE_SECONDS = 10 * 60
PLAYING_IDLE_SECONDS = 15 * 60
RESULT_IDLE_SECONDS = 2 * 60

# 접속 상태
PRESENCE_WRITE_SECONDS = 15  # last_seen_at 저장 간격
PRESENCE_TIMEOUT_SECONDS = 90  # 이 시간 동안 응답이 없으면 "접속 끊김"
CLAIM_WIN_SECONDS = 5 * 60  # 접속 끊김이 이만큼 지속되면 승리 선언 가능

# 재대국 요청 유효 시간
REMATCH_REQUEST_SECONDS = 2 * 60

# 입력 길이
NICKNAME_MAX_LENGTH = 12
ROOM_TITLE_MAX_LENGTH = 30

# 오목
OMOK_BOARD_SIZE = 15
