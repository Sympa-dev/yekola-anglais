import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.shared.utils.datetime_utils import utc_now


class Course(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Academy course with structured modules, lessons, optional PDF source metadata."""

    __tablename__ = "courses"
    __table_args__ = (
        Index("ix_courses_status_level", "status", "level"),
        Index("ix_courses_category", "category"),
    )

    slug: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False, default="A1")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    instructor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    price_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    rating: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reviews_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enrolled_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_hours: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    lessons_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="fr")
    image_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    cover_tone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    objectives: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    prerequisites: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_pdf_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_pdf_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_pdf_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")

    modules: Mapped[list["CourseModule"]] = relationship(
        back_populates="course",
        cascade="all, delete-orphan",
        order_by="CourseModule.position",
    )
    import_jobs: Mapped[list["PdfImportJob"]] = relationship(
        back_populates="course",
        cascade="all, delete-orphan",
    )


class PdfImportJob(Base, UUIDPrimaryKeyMixin):
    """Tracks PDF upload & extraction into a structured draft course."""

    __tablename__ = "pdf_import_jobs"
    __table_args__ = (Index("ix_pdf_import_jobs_status", "status"),)

    course_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("courses.id", ondelete="SET NULL"),
        nullable=True,
    )
    file_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_level: Mapped[str] = mapped_column(String(10), nullable=False, default="B1")
    auto_structure: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    total_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parsed_result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    course: Mapped[Course | None] = relationship(back_populates="import_jobs")


class CourseModule(Base, UUIDPrimaryKeyMixin):
    """Ordered module (Partie) inside a course."""

    __tablename__ = "course_modules"
    __table_args__ = (Index("ix_course_modules_course_pos", "course_id", "position"),)

    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("courses.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)

    course: Mapped[Course] = relationship(back_populates="modules")
    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="module",
        cascade="all, delete-orphan",
        order_by="Lesson.position",
    )


class Lesson(Base, UUIDPrimaryKeyMixin):
    """Ordered lesson inside a course module."""

    __tablename__ = "lessons"
    __table_args__ = (Index("ix_lessons_module_pos", "module_id", "position"),)

    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("course_modules.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False, default="reading")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    download_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    media_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pdf_page_range: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_takeaways: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    module: Mapped[CourseModule] = relationship(back_populates="lessons")
    sections: Mapped[list["LessonSection"]] = relationship(
        back_populates="lesson",
        cascade="all, delete-orphan",
        order_by="LessonSection.position",
    )
    practice: Mapped["LessonPractice | None"] = relationship(
        back_populates="lesson",
        cascade="all, delete-orphan",
        uselist=False,
    )
    quiz_questions: Mapped[list["QuizQuestion"]] = relationship(
        back_populates="lesson",
        cascade="all, delete-orphan",
        order_by="QuizQuestion.position",
    )


class LessonSection(Base, UUIDPrimaryKeyMixin):
    """Structured content block inside a lesson."""

    __tablename__ = "lesson_sections"
    __table_args__ = (Index("ix_lesson_sections_lesson_pos", "lesson_id", "position"),)

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    heading: Mapped[str] = mapped_column(String(255), nullable=False)
    paragraphs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    callout: Mapped[str | None] = mapped_column(Text, nullable=True)
    example: Mapped[str | None] = mapped_column(Text, nullable=True)

    lesson: Mapped[Lesson] = relationship(back_populates="sections")


class LessonPractice(Base, UUIDPrimaryKeyMixin):
    """Guided practice prompt attached to a lesson (1:1)."""

    __tablename__ = "lesson_practices"

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lessons.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False, default="writing")
    hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_answer: Mapped[str | None] = mapped_column(Text, nullable=True)

    lesson: Mapped[Lesson] = relationship(back_populates="practice")


class QuizQuestion(Base, UUIDPrimaryKeyMixin):
    """Multiple-choice question for a lesson quiz or certification program."""

    __tablename__ = "quiz_questions"
    __table_args__ = (Index("ix_quiz_questions_lesson_pos", "lesson_id", "position"),)

    lesson_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=True,
    )
    certification_program_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("certification_programs.id", ondelete="CASCADE"),
        nullable=True,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    correct_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    skill: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_script: Mapped[str | None] = mapped_column(Text, nullable=True)

    lesson: Mapped[Lesson | None] = relationship(back_populates="quiz_questions")


class Enrollment(Base, UUIDPrimaryKeyMixin):
    """User enrollment in a course."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("user_id", "course_id", name="uq_enrollments_user_course"),
        Index("ix_enrollments_user", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    course_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("courses.id", ondelete="CASCADE"),
        nullable=False,
    )
    enrolled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LessonProgress(Base, UUIDPrimaryKeyMixin):
    """Per-user lesson completion and best quiz score."""

    __tablename__ = "lesson_progress"
    __table_args__ = (
        UniqueConstraint("user_id", "lesson_id", name="uq_lesson_progress_user_lesson"),
        Index("ix_lesson_progress_user", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=False,
    )
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    best_quiz_score_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)


class LessonPracticeSubmission(Base, UUIDPrimaryKeyMixin):
    """Saved guided practice draft/submission per user and lesson."""

    __tablename__ = "lesson_practice_submissions"
    __table_args__ = (
        UniqueConstraint("user_id", "lesson_id", name="uq_lesson_practice_user_lesson"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lessons.id", ondelete="CASCADE"),
        nullable=False,
    )
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class Favorite(Base):
    """User favorite item across courses, library resources, and marketplace products."""

    __tablename__ = "favorites"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    target_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    target_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class CalendarEvent(Base, UUIDPrimaryKeyMixin):
    """Global or per-user learning calendar event."""

    __tablename__ = "calendar_events"
    __table_args__ = (Index("ix_calendar_events_user_date", "user_id", "date"),)

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    date: Mapped[str] = mapped_column(String(10), nullable=False)
    time: Mapped[str | None] = mapped_column(String(16), nullable=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="study")
    instructor: Mapped[str | None] = mapped_column(String(150), nullable=True)


class Notification(Base, UUIDPrimaryKeyMixin):
    """User notification item."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="info")
    read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class UserActivity(Base, UUIDPrimaryKeyMixin):
    """Recent activity feed entry displayed on the learner dashboard."""

    __tablename__ = "user_activities"
    __table_args__ = (Index("ix_user_activities_user_created", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(String(500), nullable=False)
    icon: Mapped[str] = mapped_column(String(64), nullable=False, default="book")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

