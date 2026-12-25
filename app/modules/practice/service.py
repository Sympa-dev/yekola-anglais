from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.modules.practice.models import Flashcard, PracticeAttempt, PracticeQuestion
from app.modules.practice.schemas import (
    FlashcardCreate,
    PracticeAttemptRead,
    PracticeQuestionCreate,
    PracticeQuestionResult,
)
from app.shared.utils.datetime_utils import utc_now


class PracticeService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_flashcards(
        self, *, level: str | None, category: str | None, limit: int
    ) -> list[Flashcard]:
        query = select(Flashcard).where(Flashcard.status == "published")
        if level:
            query = query.where(Flashcard.level == level)
        if category:
            query = query.where(Flashcard.category == category)
        return list(
            self._db.scalars(query.order_by(Flashcard.category, Flashcard.id).limit(limit)).all()
        )

    def create_flashcard(self, payload: FlashcardCreate, actor_id: UUID) -> Flashcard:
        card = Flashcard(**payload.model_dump(), created_by=actor_id)
        self._db.add(card)
        self._db.commit()
        self._db.refresh(card)
        return card

    def list_questions(
        self, *, level: str | None, skill: str | None, category: str | None, limit: int
    ) -> list[PracticeQuestion]:
        query = select(PracticeQuestion).where(PracticeQuestion.status == "published")
        if level:
            query = query.where(PracticeQuestion.level == level)
        if skill:
            query = query.where(PracticeQuestion.skill == skill)
        if category:
            query = query.where(PracticeQuestion.category == category)
        return list(self._db.scalars(query.order_by(PracticeQuestion.id).limit(limit)).all())

    def list_admin_questions(self, *, limit: int) -> list[PracticeQuestion]:
        return list(
            self._db.scalars(select(PracticeQuestion).order_by(PracticeQuestion.created_at.desc()).limit(limit)).all()
        )

    def create_question(self, payload: PracticeQuestionCreate, actor_id: UUID) -> PracticeQuestion:
        question = PracticeQuestion(**payload.model_dump(), created_by=actor_id)
        self._db.add(question)
        self._db.commit()
        self._db.refresh(question)
        return question

    def submit_attempt(self, user_id: UUID, answers: dict[UUID, int]) -> PracticeAttemptRead:
        ids = list(answers)
        questions = list(
            self._db.scalars(
                select(PracticeQuestion).where(
                    PracticeQuestion.id.in_(ids), PracticeQuestion.status == "published"
                )
            ).all()
        )
        by_id = {question.id: question for question in questions}
        missing = [str(question_id) for question_id in ids if question_id not in by_id]
        if missing:
            raise AppException(
                "One or more questions are unavailable",
                code="INVALID_PRACTICE_QUESTION",
                details={"questionIds": missing},
                status_code=422,
            )
        results: list[PracticeQuestionResult] = []
        correct_count = 0
        for question_id in ids:
            question = by_id[question_id]
            selected = answers[question_id]
            if selected < 0 or selected >= len(question.options):
                raise AppException(
                    "Selected option does not exist",
                    code="INVALID_PRACTICE_ANSWER",
                    details={"questionId": str(question_id)},
                    status_code=422,
                )
            correct = selected == question.correct_index
            correct_count += int(correct)
            results.append(
                PracticeQuestionResult(
                    question_id=question.id,
                    selected_index=selected,
                    correct_index=question.correct_index,
                    correct=correct,
                    explanation=question.explanation,
                )
            )
        total = len(ids)
        percentage = round(correct_count * 100 / total)
        attempt = PracticeAttempt(
            user_id=user_id,
            question_count=total,
            correct_count=correct_count,
            percentage=percentage,
            results=[item.model_dump(mode="json", by_alias=True) for item in results],
            submitted_at=utc_now(),
        )
        self._db.add(attempt)
        self._db.commit()
        self._db.refresh(attempt)
        return PracticeAttemptRead.model_validate(attempt)
