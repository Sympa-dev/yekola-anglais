import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.shared.utils.datetime_utils import utc_now


class Flashcard(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "flashcards"
    __table_args__ = (Index("ix_flashcards_status_level_category", "status", "level", "category"),)

    level: Mapped[str] = mapped_column(String(10), nullable=False, default="A1")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    front: Mapped[str] = mapped_column(Text, nullable=False)
    back: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="published")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )


class PracticeQuestion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "practice_questions"
    __table_args__ = (
        Index("ix_practice_questions_status_level_skill", "status", "level", "skill"),
    )

    level: Mapped[str] = mapped_column(String(10), nullable=False, default="A1")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    skill: Mapped[str] = mapped_column(String(64), nullable=False, default="grammar")
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    correct_index: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )


class PracticeAttempt(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "practice_attempts"
    __table_args__ = (Index("ix_practice_attempts_user_submitted", "user_id", "submitted_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    question_count: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
