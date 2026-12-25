from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

T = TypeVar("T")

CourseStatus = Literal["draft", "pending", "published"]
LessonType = Literal["video", "audio", "reading", "quiz"]
PracticeTaskType = Literal["writing", "speaking", "transformation"]
FavoriteTargetType = Literal["course", "resource", "product"]


class CamelModel(BaseModel):
    """Base schema serialized in camelCase for direct Angular frontend compatibility."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class CamelPaginatedResponse(CamelModel, Generic[T]):
    """Standard pagination envelope from the specification: { items, total, page, pageSize }."""

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


# --- Course tree input/output schemas ---


class LessonSectionInput(CamelModel):
    heading: str = Field(min_length=1, max_length=255)
    paragraphs: list[str] = Field(default_factory=list)
    callout: str | None = None
    example: str | None = None


class LessonSectionRead(LessonSectionInput):
    id: UUID


class LessonPracticeInput(CamelModel):
    prompt: str = Field(min_length=1)
    task_type: PracticeTaskType = "writing"
    hint: str | None = None
    model_answer: str | None = None


class LessonPracticeRead(LessonPracticeInput):
    id: UUID


class QuizQuestionInput(CamelModel):
    prompt: str = Field(min_length=1)
    options: list[str] = Field(min_length=2)
    correct_index: int = Field(ge=0)
    explanation: str | None = None
    level: str | None = None
    skill: str | None = None
    audio_script: str | None = None

    @model_validator(mode="after")
    def correct_answer_must_be_an_option(self) -> "QuizQuestionInput":
        if self.correct_index >= len(self.options):
            raise ValueError("correctIndex must refer to an existing option")
        return self


class QuizQuestionPublicRead(CamelModel):
    """Question returned to learners/public without correctIndex or explanation."""

    id: UUID
    position: int
    prompt: str
    options: list[str]
    level: str | None = None
    skill: str | None = None
    audio_script: str | None = None


class QuizQuestionAdminRead(QuizQuestionPublicRead):
    """Full question returned only to admins/editors."""

    correct_index: int
    explanation: str | None = None


class LessonInput(CamelModel):
    title: str = Field(min_length=1, max_length=255)
    type: LessonType = "reading"
    duration_minutes: int = Field(default=15, ge=1, le=600)
    summary: str | None = None
    content: str | None = None
    download_name: str | None = None
    media_key: str | None = None
    pdf_page_range: str | None = None
    pdf_source_text: str | None = None
    key_takeaways: list[str] = Field(default_factory=list)
    sections: list[LessonSectionInput] = Field(default_factory=list)
    practice: LessonPracticeInput | None = None
    quiz_questions: list[QuizQuestionInput] = Field(default_factory=list)


class LessonRead(CamelModel):
    id: UUID
    position: int
    title: str
    type: str
    duration_minutes: int
    summary: str | None = None
    content: str | None = None
    download_name: str | None = None
    media_key: str | None = None
    pdf_page_range: str | None = None
    pdf_source_text: str | None = None
    key_takeaways: list[str] = Field(default_factory=list)
    sections: list[LessonSectionRead] = Field(default_factory=list)
    practice: LessonPracticeRead | None = None
    quiz_questions: list[QuizQuestionPublicRead | QuizQuestionAdminRead] = Field(default_factory=list)


class CourseModuleInput(CamelModel):
    title: str = Field(min_length=1, max_length=255)
    lessons: list[LessonInput] = Field(default_factory=list)


class CourseModuleRead(CamelModel):
    id: UUID
    position: int
    title: str
    lessons: list[LessonRead] = Field(default_factory=list)


class CourseSummaryRead(CamelModel):
    id: UUID
    slug: str
    title: str
    subtitle: str | None = None
    description: str | None = None
    level: str
    category: str
    instructor_id: UUID | None = None
    price_usd: Decimal
    rating: float
    reviews_count: int
    enrolled_count: int
    duration_hours: float
    lessons_count: int
    language: str
    image_url: str | None = None
    cover_tone: str | None = None
    featured: bool
    objectives: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    source_pdf_name: str | None = None
    source_pdf_pages: int | None = None
    status: str
    updated_at: datetime


class CourseDetailRead(CourseSummaryRead):
    modules: list[CourseModuleRead] = Field(default_factory=list)


class CourseCreate(CamelModel):
    title: str = Field(min_length=1, max_length=255)
    slug: str | None = None
    subtitle: str | None = None
    description: str | None = None
    level: str = "A1"
    category: str = "General"
    price_usd: Decimal = Field(default=Decimal("0.00"), ge=0)
    language: str = "fr"
    image_url: str | None = None
    cover_tone: str | None = None
    featured: bool = False
    objectives: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    status: CourseStatus = "draft"
    modules: list[CourseModuleInput] = Field(default_factory=list)


class CourseUpdate(CourseCreate):
    pass


class CourseStatusUpdate(CamelModel):
    status: CourseStatus


# --- PDF import schemas ---


class PdfImportJobRead(CamelModel):
    job_id: UUID
    course_id: UUID | None = None
    file_name: str
    target_level: str
    auto_structure: bool
    status: str
    total_pages: int | None = None
    parsed_result: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class SignedUrlRead(CamelModel):
    url: str
    expires_in: int
    file_name: str | None = None


# --- Learning & player schemas ---


class LessonProgressUpdate(CamelModel):
    completed: bool


class LessonProgressRead(CamelModel):
    lesson_id: UUID
    completed: bool
    completed_at: datetime | None = None
    best_quiz_score_pct: int | None = None


class LessonPracticeSubmissionUpdate(CamelModel):
    answer_text: str


class LessonPracticeSubmissionRead(CamelModel):
    lesson_id: UUID
    answer_text: str
    feedback_text: str | None = None
    updated_at: datetime


class QuizSubmitRequest(CamelModel):
    answers: dict[str, Annotated[int, Field(ge=0)]]


class QuizQuestionResult(CamelModel):
    question_id: str
    selected_index: int | None = None
    correct_index: int
    correct: bool
    explanation: str | None = None


class QuizSubmitResponse(CamelModel):
    score: int
    total: int
    percentage: int
    lesson_completed: bool
    results: list[QuizQuestionResult]


class EnrollmentRead(CamelModel):
    id: UUID
    course_id: UUID
    enrolled_at: datetime
    completed_at: datetime | None = None


class LearnLessonState(CamelModel):
    lesson_id: UUID
    completed: bool
    best_quiz_score_pct: int | None = None
    practice_answer_text: str | None = None


class CourseLearnRead(CamelModel):
    course: CourseDetailRead
    lesson_states: dict[str, LearnLessonState]
    completion_pct: int


class EnrolledCourseProgress(CamelModel):
    course: CourseSummaryRead
    completed_lessons: int
    total_lessons: int
    completion_pct: int
    enrolled_at: datetime


class ActivityRead(CamelModel):
    id: UUID
    text: str
    icon: str
    created_at: datetime


class LearnerDashboardRead(CamelModel):
    enrolled_courses_count: int
    completed_lessons_count: int
    favorites_count: int
    unread_notifications_count: int
    enrolled_courses: list[EnrolledCourseProgress]
    recent_activities: list[ActivityRead]


class FavoriteCreate(CamelModel):
    target_id: str = Field(min_length=1, max_length=100)
    target_type: FavoriteTargetType


class FavoriteRead(CamelModel):
    target_id: str
    target_type: str
    created_at: datetime


class CalendarEventCreate(CamelModel):
    title: str = Field(min_length=1, max_length=255)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str | None = None
    type: str = "study"
    instructor: str | None = None


class CalendarEventRead(CamelModel):
    id: UUID
    user_id: UUID | None = None
    title: str
    date: str
    time: str | None = None
    type: str
    instructor: str | None = None


class NotificationRead(CamelModel):
    id: UUID
    title: str
    message: str
    category: str
    read: bool
    created_at: datetime

