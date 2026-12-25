# ruff: noqa: B008

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.infrastructure.database.session import get_db
from app.modules.identity.dependencies import get_current_user, require_roles
from app.modules.identity.schemas import AuthenticatedUser
from app.modules.practice.schemas import (
    FlashcardCreate,
    FlashcardRead,
    PracticeAttemptRead,
    PracticeAttemptSubmit,
    PracticeQuestionAdminRead,
    PracticeQuestionCreate,
    PracticeQuestionRead,
)
from app.modules.practice.service import PracticeService
from app.shared.enums.identity import RoleCode

router = APIRouter(prefix="/practice", tags=["Practice"])


@router.get("/flashcards", response_model=list[FlashcardRead])
def list_flashcards(
    level: str | None = None,
    category: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[FlashcardRead]:
    cards = PracticeService(db).list_flashcards(level=level, category=category, limit=limit)
    return [FlashcardRead.model_validate(card) for card in cards]


@router.post("/admin/flashcards", response_model=FlashcardRead, status_code=status.HTTP_201_CREATED)
def create_flashcard(
    payload: FlashcardCreate,
    current_user: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> FlashcardRead:
    card = PracticeService(db).create_flashcard(payload, current_user.user_id)
    return FlashcardRead.model_validate(card)


@router.get("/questions", response_model=list[PracticeQuestionRead])
def list_questions(
    level: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[PracticeQuestionRead]:
    questions = PracticeService(db).list_questions(
        level=level, skill=skill, category=category, limit=limit
    )
    return [PracticeQuestionRead.model_validate(question) for question in questions]


@router.get("/admin/questions", response_model=list[PracticeQuestionAdminRead])
def list_admin_questions(
    limit: int = Query(default=100, ge=1, le=200),
    _: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> list[PracticeQuestionAdminRead]:
    questions = PracticeService(db).list_admin_questions(limit=limit)
    return [PracticeQuestionAdminRead.model_validate(question) for question in questions]


@router.post(
    "/admin/questions",
    response_model=PracticeQuestionAdminRead,
    status_code=status.HTTP_201_CREATED,
)
def create_question(
    payload: PracticeQuestionCreate,
    current_user: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> PracticeQuestionAdminRead:
    question = PracticeService(db).create_question(payload, current_user.user_id)
    return PracticeQuestionAdminRead.model_validate(question)


@router.post("/attempts", response_model=PracticeAttemptRead, status_code=status.HTTP_201_CREATED)
def submit_attempt(
    payload: PracticeAttemptSubmit,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PracticeAttemptRead:
    return PracticeService(db).submit_attempt(current_user.user_id, payload.answers)
