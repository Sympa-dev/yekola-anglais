from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppException, ConflictException, NotFoundException
from app.modules.academy.models import QuizQuestion
from app.modules.audit.service import AuditService
from app.modules.certifications.models import (
    Certificate,
    CertificateNumberCounter,
    CertificationAttempt,
    CertificationProgram,
)
from app.modules.certifications.schemas import (
    CertificateVerificationRead,
    CertificationAttemptRead,
    CertificationProgramCreate,
    CertificationQuestionCreate,
    CertificationQuestionResult,
)
from app.modules.users.models import Profile
from app.shared.utils.datetime_utils import utc_now


class CertificationService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_programs(
        self, *, include_unpublished: bool = False
    ) -> list[CertificationProgram]:
        query = select(CertificationProgram)
        if not include_unpublished:
            query = query.where(CertificationProgram.status == "published")
        return list(self._db.scalars(query.order_by(CertificationProgram.title)).all())

    def get_program(
        self, program_id: UUID, *, include_unpublished: bool = False
    ) -> tuple[CertificationProgram, list[QuizQuestion]]:
        program = self._db.get(CertificationProgram, program_id)
        if program is None or (not include_unpublished and program.status != "published"):
            raise NotFoundException(
                "Certification program not found", code="CERTIFICATION_NOT_FOUND"
            )
        questions = list(
            self._db.scalars(
                select(QuizQuestion)
                .where(QuizQuestion.certification_program_id == program_id)
                .order_by(QuizQuestion.position)
            ).all()
        )
        return program, questions

    def create_program(
        self, payload: CertificationProgramCreate, actor_id: UUID
    ) -> CertificationProgram:
        program = CertificationProgram(**payload.model_dump(), created_by=actor_id)
        self._db.add(program)
        try:
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictException(
                "A certification program with this slug already exists",
                code="DUPLICATE_CERTIFICATION_SLUG",
            ) from exc
        self._db.refresh(program)
        return program

    def replace_questions(
        self, program_id: UUID, questions_payload: list[CertificationQuestionCreate]
    ) -> list[QuizQuestion]:
        program = self._db.get(CertificationProgram, program_id)
        if program is None:
            raise NotFoundException(
                "Certification program not found", code="CERTIFICATION_NOT_FOUND"
            )
        if program.status != "draft":
            raise ConflictException(
                "Questions can only be changed while a program is in draft",
                code="CERTIFICATION_NOT_DRAFT",
            )
        existing_attempts = self._db.scalar(
            select(CertificationAttempt.id)
            .where(CertificationAttempt.program_id == program_id)
            .limit(1)
        )
        if existing_attempts:
            raise ConflictException(
                "Questions cannot be changed after an exam attempt",
                code="CERTIFICATION_HAS_ATTEMPTS",
            )
        existing = list(
            self._db.scalars(
                select(QuizQuestion).where(
                    QuizQuestion.certification_program_id == program_id
                )
            ).all()
        )
        for question in existing:
            self._db.delete(question)
        created = [
            QuizQuestion(
                certification_program_id=program_id,
                position=position,
                prompt=payload.prompt,
                options=payload.options,
                correct_index=payload.correct_index,
                explanation=payload.explanation,
                level=program.level,
                skill=payload.skill,
            )
            for position, payload in enumerate(questions_payload, start=1)
        ]
        self._db.add_all(created)
        self._db.commit()
        for question in created:
            self._db.refresh(question)
        return created

    def set_program_status(
        self, program_id: UUID, status: str, actor_id: UUID
    ) -> CertificationProgram:
        program = self._db.get(CertificationProgram, program_id)
        if program is None:
            raise NotFoundException(
                "Certification program not found", code="CERTIFICATION_NOT_FOUND"
            )
        if status == "published":
            question_count = self._db.scalar(
                select(func.count()).select_from(QuizQuestion).where(
                    QuizQuestion.certification_program_id == program_id
                )
            ) or 0
            if question_count == 0:
                raise ConflictException(
                    "Add exam questions before publishing",
                    code="NO_CERTIFICATION_QUESTIONS",
                )
        program.status = status
        AuditService(self._db).record(
            action="certification.program_status_change",
            actor_id=actor_id,
            target_type="certification_program",
            target_id=str(program.id),
            metadata={"status": status},
        )
        self._db.commit()
        self._db.refresh(program)
        return program

    def submit_attempt(
        self, program_id: UUID, user_id: UUID, answers: dict[UUID, int]
    ) -> CertificationAttemptRead:
        program = self._db.scalar(
            select(CertificationProgram).where(
                CertificationProgram.id == program_id,
                CertificationProgram.status == "published",
            ).with_for_update()
        )
        if program is None:
            raise NotFoundException(
                "Certification program not found", code="CERTIFICATION_NOT_FOUND"
            )
        questions = list(
            self._db.scalars(
                select(QuizQuestion)
                .where(QuizQuestion.certification_program_id == program_id)
                .order_by(QuizQuestion.position)
            ).all()
        )
        if not questions:
            raise ConflictException(
                "This certification has no questions", code="NO_CERTIFICATION_QUESTIONS"
            )
        attempt_count = self._db.scalar(
            select(func.count()).select_from(CertificationAttempt).where(
                CertificationAttempt.user_id == user_id,
                CertificationAttempt.program_id == program_id,
            )
        ) or 0
        if program.attempt_limit is not None and attempt_count >= program.attempt_limit:
            raise ConflictException(
                "Certification attempt limit reached", code="ATTEMPT_LIMIT_REACHED"
            )
        existing_certificate = self._db.scalar(
            select(Certificate.id).where(
                Certificate.user_id == user_id,
                Certificate.program_id == program_id,
            )
        )
        if existing_certificate:
            raise ConflictException(
                "A certificate has already been issued for this program",
                code="CERTIFICATE_ALREADY_ISSUED",
            )

        question_by_id = {question.id: question for question in questions}
        unknown_ids = [
            str(question_id) for question_id in answers if question_id not in question_by_id
        ]
        if unknown_ids:
            raise AppException(
                "Answers contain questions that do not belong to this certification",
                code="INVALID_CERTIFICATION_ANSWER",
                details={"questionIds": unknown_ids},
                status_code=422,
            )

        score = 0
        results: list[CertificationQuestionResult] = []
        for question in questions:
            selected = answers.get(question.id)
            if selected is not None and (selected < 0 or selected >= len(question.options)):
                raise AppException(
                    "Selected option does not exist",
                    code="INVALID_CERTIFICATION_ANSWER",
                    details={"questionId": str(question.id)},
                    status_code=422,
                )
            correct = selected is not None and selected == question.correct_index
            score += int(correct)
            results.append(
                CertificationQuestionResult(
                    question_id=question.id,
                    selected_index=selected,
                    correct_index=question.correct_index,
                    correct=correct,
                    explanation=question.explanation,
                )
            )
        total = len(questions)
        percentage = round(score * 100 / total)
        passed = percentage >= program.passing_score_pct
        attempt = CertificationAttempt(
            user_id=user_id,
            program_id=program_id,
            score=score,
            total=total,
            percentage=percentage,
            passed=passed,
            submitted_at=utc_now(),
        )
        self._db.add(attempt)
        self._db.flush()
        certificate_number = None
        if passed:
            year = datetime.now(UTC).year
            counter_table = CertificateNumberCounter.__table__
            dialect = self._db.bind.dialect.name
            if dialect == "postgresql":
                insert_stmt = (
                    pg_insert(counter_table)
                    .values(year=year, last_value=0)
                    .on_conflict_do_nothing(index_elements=["year"])
                )
            elif dialect == "sqlite":
                insert_stmt = (
                    sqlite_insert(counter_table)
                    .values(year=year, last_value=0)
                    .on_conflict_do_nothing(index_elements=["year"])
                )
            else:
                if self._db.get(CertificateNumberCounter, year) is None:
                    self._db.add(CertificateNumberCounter(year=year, last_value=0))
                    self._db.flush()
                insert_stmt = None
            if insert_stmt is not None:
                self._db.execute(insert_stmt)
            next_value = self._db.scalar(
                update(CertificateNumberCounter)
                .where(CertificateNumberCounter.year == year)
                .values(last_value=CertificateNumberCounter.last_value + 1)
                .returning(CertificateNumberCounter.last_value)
            )
            if next_value is None:
                raise RuntimeError("Could not allocate a certificate number")
            certificate_number = f"YKA-{year}-{next_value:06d}"
            self._db.add(
                Certificate(
                    certificate_number=certificate_number,
                    number_year=year,
                    number_sequence=next_value,
                    user_id=user_id,
                    program_id=program_id,
                    attempt_id=attempt.id,
                    issued_at=utc_now(),
                )
            )
        self._db.commit()
        self._db.refresh(attempt)
        return CertificationAttemptRead(
            id=attempt.id,
            score=score,
            total=total,
            percentage=percentage,
            passed=passed,
            submitted_at=attempt.submitted_at,
            certificate_number=certificate_number,
            results=results,
        )

    def verify_certificate(self, certificate_number: str) -> CertificateVerificationRead:
        row = self._db.execute(
            select(Certificate, CertificationProgram, Profile)
            .join(CertificationProgram, CertificationProgram.id == Certificate.program_id)
            .join(Profile, Profile.id == Certificate.user_id)
            .where(Certificate.certificate_number == certificate_number)
        ).first()
        if row is None:
            return CertificateVerificationRead(status="not_found")
        certificate, program, recipient = row
        return CertificateVerificationRead(
            status="revoked" if certificate.revoked_at else "valid",
            certificate_number=certificate.certificate_number,
            recipient_name=recipient.display_name,
            program_title=program.title,
            level=program.level,
            issued_at=certificate.issued_at,
        )

    def set_certificate_revoked(
        self, certificate_id: UUID, *, revoked: bool, actor_id: UUID
    ) -> Certificate:
        certificate = self._db.get(Certificate, certificate_id)
        if certificate is None:
            raise NotFoundException("Certificate not found", code="CERTIFICATE_NOT_FOUND")
        if revoked and certificate.revoked_at is None:
            certificate.revoked_at = utc_now()
            certificate.revoked_by = actor_id
            action = "certificate.revoke"
        elif not revoked and certificate.revoked_at is not None:
            certificate.revoked_at = None
            certificate.revoked_by = None
            action = "certificate.restore"
        else:
            raise ConflictException(
                "Certificate already has the requested status",
                code="CERTIFICATE_STATUS_UNCHANGED",
            )
        AuditService(self._db).record(
            action=action,
            actor_id=actor_id,
            target_type="certificate",
            target_id=str(certificate.id),
            metadata={"certificateNumber": certificate.certificate_number},
        )
        self._db.commit()
        self._db.refresh(certificate)
        return certificate

    def list_certificates(self, *, limit: int = 100) -> list[Certificate]:
        return list(
            self._db.scalars(select(Certificate).order_by(Certificate.issued_at.desc()).limit(limit)).all()
        )
