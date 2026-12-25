from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class CertificationSchema(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class CertificationProgramCreate(CertificationSchema):
    slug: str = Field(min_length=2, max_length=160, pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    level: str = Field(default="A1", min_length=1, max_length=10)
    passing_score_pct: int = Field(default=70, ge=1, le=100)
    duration_minutes: int = Field(default=60, ge=1, le=600)
    attempt_limit: int | None = Field(default=3, ge=1, le=100)
    status: Literal["draft", "published", "archived"] = "draft"


class CertificationProgramStatusUpdate(CertificationSchema):
    status: Literal["draft", "published", "archived"]


class CertificationProgramRead(CertificationSchema):
    id: UUID
    slug: str
    title: str
    description: str | None = None
    level: str
    passing_score_pct: int
    duration_minutes: int
    attempt_limit: int | None
    status: str


class CertificationQuestionCreate(CertificationSchema):
    prompt: str = Field(min_length=1)
    options: list[str] = Field(min_length=2, max_length=8)
    correct_index: int = Field(ge=0)
    explanation: str | None = None
    skill: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def correct_answer_must_be_an_option(self) -> "CertificationQuestionCreate":
        if self.correct_index >= len(self.options):
            raise ValueError("correctIndex must refer to an existing option")
        return self


class CertificationQuestionRead(CertificationSchema):
    id: UUID
    position: int
    prompt: str
    options: list[str]
    skill: str | None = None


class CertificationQuestionAdminRead(CertificationQuestionRead):
    correct_index: int
    explanation: str | None = None


class CertificationExamRead(CertificationProgramRead):
    questions: list[CertificationQuestionRead]


class CertificationExamAdminRead(CertificationProgramRead):
    questions: list[CertificationQuestionAdminRead]


class CertificationAttemptSubmit(CertificationSchema):
    answers: dict[UUID, int] = Field(min_length=1, max_length=200)


class CertificationQuestionResult(CertificationSchema):
    question_id: UUID
    selected_index: int | None
    correct_index: int
    correct: bool
    explanation: str | None = None


class CertificationAttemptRead(CertificationSchema):
    id: UUID
    score: int
    total: int
    percentage: int
    passed: bool
    submitted_at: datetime
    certificate_number: str | None = None
    results: list[CertificationQuestionResult]


class CertificateVerificationRead(CertificationSchema):
    status: Literal["valid", "revoked", "not_found"]
    certificate_number: str | None = None
    recipient_name: str | None = None
    program_title: str | None = None
    level: str | None = None
    issued_at: datetime | None = None


class CertificateAdminRead(CertificationSchema):
    id: UUID
    certificate_number: str
    user_id: UUID
    program_id: UUID
    issued_at: datetime
    revoked_at: datetime | None = None
    revoked_by: UUID | None = None
