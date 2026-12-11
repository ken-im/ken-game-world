"""SQLAlchemy ORM 모델 (사용자 / 방 / 참가자 / 착수 이력)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class RoomStatus(StrEnum):
    WAITING = "WAITING"
    PLAYING = "PLAYING"
    FINISHED = "FINISHED"
    ABORTED = "ABORTED"


ACTIVE_STATUSES = (RoomStatus.WAITING, RoomStatus.PLAYING)


class Base(DeclarativeBase):
    pass


class AppUser(Base):
    """사전 등록 사용자."""

    __tablename__ = "app_user"
    __table_args__ = ({"comment": "사전 등록 사용자"},)

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="사용자 식별자")
    login_id: Mapped[str] = mapped_column(String(30), unique=True, comment="로그인 아이디")
    password_hash: Mapped[str] = mapped_column(
        String(255), comment="비밀번호 해시 (salt$hash, PBKDF2-SHA256)"
    )
    default_nickname: Mapped[str | None] = mapped_column(String(20), comment="최근 사용 별칭")
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default=text("true"), comment="false면 로그인 불가"
    )
    is_admin: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), comment="관리자 여부"
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="최근 로그인 일시"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="등록 일시"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), comment="수정 일시"
    )


class GameRoom(Base):
    """방 (대국 단위)."""

    __tablename__ = "game_room"
    __table_args__ = (
        Index("ix_game_room_status_game_key", "status", "game_key"),
        {"comment": "방 (대국 단위)"},
    )

    room_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment="방 식별자")
    game_key: Mapped[str] = mapped_column(String(30), comment="게임 종류 (게임 레지스트리 키)")
    title: Mapped[str] = mapped_column(String(50), comment="방 제목")
    status: Mapped[str] = mapped_column(
        String(10), comment="WAITING / PLAYING / FINISHED / ABORTED"
    )
    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app_user.user_id"), comment="방장"
    )
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, comment="게임별 현재 상태")
    current_seat: Mapped[int | None] = mapped_column(SmallInteger, comment="현재 차례 좌석")
    version: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), comment="방이 바뀔 때마다 +1"
    )
    winner_seat: Mapped[int | None] = mapped_column(
        SmallInteger, comment="승자 좌석 (무승부/미종료는 NULL)"
    )
    result_reason: Mapped[str | None] = mapped_column(String(30), comment="종료 사유")
    rematch_room_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("game_room.room_id"), comment="재대국으로 만들어진 다음 방"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="생성 일시"
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="대국 시작 일시"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="종료 일시"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), comment="수정 일시"
    )


class RoomPlayer(Base):
    """방 참가자 (좌석)."""

    __tablename__ = "room_player"
    __table_args__ = (
        UniqueConstraint("room_id", "user_id", name="uq_room_player_room_user"),
        Index("ix_room_player_user_id", "user_id"),
        {"comment": "방 참가자 (좌석)"},
    )

    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("game_room.room_id"), primary_key=True, comment="방 식별자"
    )
    seat: Mapped[int] = mapped_column(
        SmallInteger, primary_key=True, autoincrement=False, comment="좌석 번호 (0부터)"
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app_user.user_id"), comment="사용자 식별자"
    )
    nickname: Mapped[str] = mapped_column(String(20), comment="입장 시점 별칭")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="입장 일시"
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="마지막 응답 일시"
    )
    present_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="끊기지 않고 접속해 있기 시작한 일시",
    )
    rematch_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="재대국 요청 일시"
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment="퇴장 일시")


class GameMove(Base):
    """착수 이력."""

    __tablename__ = "game_move"
    __table_args__ = ({"comment": "착수 이력"},)

    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("game_room.room_id"), primary_key=True, comment="방 식별자"
    )
    move_no: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=False, comment="수 번호 (1부터)"
    )
    seat: Mapped[int] = mapped_column(SmallInteger, comment="착수한 좌석")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, comment="게임별 착수 내용")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="착수 일시"
    )
