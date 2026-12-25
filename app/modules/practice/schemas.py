from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class PracticeSchema(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class FlashcardRead(PracticeSchema):
    id: UUID
    level: str
    category: str
    front: str
    back: str


class FlashcardCreate(PracticeSchema):
    level: str = Field(default="A1", min_length=1, max_length=10)
    category: str = Field(default="General", min_length=1, max_length=100)
    front: str = Field(min_length=1)
    back: str = Field(min_length=1)
    status: str = Field(default="published", pattern="^(draft|published|archived)$")


class PracticeQuestionRead(PracticeSchema):
    id: UUID
    level: str
    category: str
    skill: str
    prompt: str
    options: list[str]


class PracticeQuestionAdminRead(PracticeQuestionRead):
    correct_index: int
    explanation: str | None = None
    status: str


class PracticeQuestionCreate(PracticeSchema):
    level: str = Field(default="A1", min_length=1, max_length=10)
    category: str = Field(default="General", min_length=1, max_length=100)
    skill: str = Field(default="grammar", min_length=1, max_length=64)
    prompt: str = Field(min_length=1)
    options: list[str] = Field(min_length=2, max_length=8)
    correct_index: int = Field(ge=0)
    explanation: str | None = None
    status: str = Field(default="draft", pattern="^(draft|published|archived)$")

    @model_validator(mode="after")
    def correct_answer_must_be_an_option(self) -> "PracticeQuestionCreate":
        if self.correct_index >= len(self.options):
            raise ValueError("correctIndex must refer to an existing option")
        return self


class PracticeAttemptSubmit(PracticeSchema):
    answers: dict[UUID, int] = Field(min_length=1, max_length=100)


class PracticeQuestionResult(PracticeSchema):
    question_id: UUID
    selected_index: int | None
    correct_index: int
    correct: bool
    explanation: str | None = None


class PracticeAttemptRead(PracticeSchema):
    id: UUID
    question_count: int
    correct_count: int
    percentage: int
    results: list[PracticeQuestionResult]
    submitted_at: datetime
