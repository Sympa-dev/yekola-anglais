# ruff: noqa: B008

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.infrastructure.database.session import get_db
from app.modules.certifications.schemas import (
    CertificateAdminRead,
    CertificateVerificationRead,
    CertificationAttemptRead,
    CertificationAttemptSubmit,
    CertificationExamAdminRead,
    CertificationExamRead,
    CertificationProgramCreate,
    CertificationProgramRead,
    CertificationProgramStatusUpdate,
    CertificationQuestionAdminRead,
    CertificationQuestionCreate,
)
from app.modules.certifications.service import CertificationService
from app.modules.identity.dependencies import get_current_user, require_roles
from app.modules.identity.schemas import AuthenticatedUser
from app.shared.enums.identity import RoleCode

router = APIRouter(prefix="/certifications", tags=["Certifications"])
ADMIN_ROLES = (RoleCode.ADMIN, RoleCode.SUPER_ADMIN)


def _exam_response(program, questions, *, admin: bool):
    question_schema = CertificationQuestionAdminRead if admin else None
    if admin:
        serialized_questions = [question_schema.model_validate(question) for question in questions]
        return CertificationExamAdminRead.model_validate(
            {
                **CertificationProgramRead.model_validate(program).model_dump(),
                "questions": serialized_questions,
            }
        )
    return CertificationExamRead.model_validate(
        {
            **CertificationProgramRead.model_validate(program).model_dump(),
            "questions": [
                {
                    "id": question.id,
                    "position": question.position,
                    "prompt": question.prompt,
                    "options": question.options,
                    "skill": question.skill,
                }
                for question in questions
            ],
        }
    )


@router.get("", response_model=list[CertificationProgramRead])
def list_certification_programs(db: Session = Depends(get_db)) -> list[CertificationProgramRead]:
    programs = CertificationService(db).list_programs()
    return [CertificationProgramRead.model_validate(program) for program in programs]


@router.get(
    "/verify/{certificate_number}",
    response_model=CertificateVerificationRead,
    response_model_exclude_none=True,
)
def verify_certificate(
    certificate_number: str,
    db: Session = Depends(get_db),
) -> CertificateVerificationRead:
    return CertificationService(db).verify_certificate(certificate_number)


@router.post(
    "/admin/programs",
    response_model=CertificationProgramRead,
    status_code=status.HTTP_201_CREATED,
)
def create_program(
    payload: CertificationProgramCreate,
    current_user: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> CertificationProgramRead:
    program = CertificationService(db).create_program(payload, current_user.user_id)
    return CertificationProgramRead.model_validate(program)


@router.patch("/admin/programs/{program_id}/status", response_model=CertificationProgramRead)
def set_program_status(
    program_id: UUID,
    payload: CertificationProgramStatusUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> CertificationProgramRead:
    program = CertificationService(db).set_program_status(
        program_id, payload.status, current_user.user_id
    )
    return CertificationProgramRead.model_validate(program)


@router.put(
    "/admin/programs/{program_id}/questions",
    response_model=list[CertificationQuestionAdminRead],
)
def replace_program_questions(
    program_id: UUID,
    questions: list[CertificationQuestionCreate] = Body(min_length=1, max_length=200),
    _: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[CertificationQuestionAdminRead]:
    items = CertificationService(db).replace_questions(program_id, questions)
    return [CertificationQuestionAdminRead.model_validate(item) for item in items]


@router.get("/admin/programs/{program_id}", response_model=CertificationExamAdminRead)
def get_admin_program(
    program_id: UUID,
    _: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> CertificationExamAdminRead:
    program, questions = CertificationService(db).get_program(program_id, include_unpublished=True)
    return _exam_response(program, questions, admin=True)


@router.get("/{program_id}", response_model=CertificationExamRead)
def get_program(program_id: UUID, db: Session = Depends(get_db)) -> CertificationExamRead:
    program, questions = CertificationService(db).get_program(program_id)
    return _exam_response(program, questions, admin=False)


@router.post(
    "/{program_id}/attempts",
    response_model=CertificationAttemptRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_attempt(
    program_id: UUID,
    payload: CertificationAttemptSubmit,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CertificationAttemptRead:
    return CertificationService(db).submit_attempt(
        program_id, current_user.user_id, payload.answers
    )


@router.get("/admin/certificates", response_model=list[CertificateAdminRead])
def list_certificates(
    limit: int = Query(default=100, ge=1, le=500),
    _: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> list[CertificateAdminRead]:
    items = CertificationService(db).list_certificates(limit=limit)
    return [CertificateAdminRead.model_validate(item) for item in items]


@router.patch("/admin/certificates/{certificate_id}/status", response_model=CertificateAdminRead)
def set_certificate_status(
    certificate_id: UUID,
    revoked: bool = Query(...),
    current_user: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> CertificateAdminRead:
    certificate = CertificationService(db).set_certificate_revoked(
        certificate_id, revoked=revoked, actor_id=current_user.user_id
    )
    return CertificateAdminRead.model_validate(certificate)
