import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.shared.utils.datetime_utils import utc_now


class CertificationProgram(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "certification_programs"
    __table_args__ = (Index("ix_certification_programs_status_level", "status", "level"),)

    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False, default="A1")
    passing_score_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=70)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    attempt_limit: Mapped[int | None] = mapped_column(Integer, nullable=True, default=3)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )


class CertificationAttempt(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "certification_attempts"
    __table_args__ = (
        Index("ix_certification_attempts_user_program", "user_id", "program_id"),
        Index("ix_certification_attempts_program_submitted", "program_id", "submitted_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    program_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("certification_programs.id", ondelete="CASCADE"),
        nullable=False,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class CertificateNumberCounter(Base):
    __tablename__ = "certificate_number_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Certificate(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "certificates"
    __table_args__ = (
        UniqueConstraint("certificate_number", name="uq_certificates_number"),
        UniqueConstraint("user_id", "program_id", name="uq_certificates_user_program"),
        Index("ix_certificates_program", "program_id"),
    )

    certificate_number: Mapped[str] = mapped_column(String(32), nullable=False)
    number_year: Mapped[int] = mapped_column(Integer, nullable=False)
    number_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    program_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("certification_programs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("certification_attempts.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
