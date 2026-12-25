import logging
import re
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import (
    AppException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.infrastructure.supabase.storage import SupabaseStorageClient
from app.modules.academy.models import (
    CalendarEvent,
    Course,
    CourseModule,
    Enrollment,
    Favorite,
    Lesson,
    LessonPractice,
    LessonPracticeSubmission,
    LessonProgress,
    LessonSection,
    Notification,
    PdfImportJob,
    QuizQuestion,
    UserActivity,
)
from app.modules.academy.pdf_parser import parse_pdf_to_course_draft
from app.modules.academy.schemas import (
    CalendarEventCreate,
    CourseCreate,
    CourseDetailRead,
    CourseModuleInput,
    CourseModuleRead,
    CourseSummaryRead,
    CourseUpdate,
    FavoriteCreate,
    LessonPracticeRead,
    LessonRead,
    LessonSectionRead,
    QuizQuestionAdminRead,
    QuizQuestionPublicRead,
    QuizQuestionResult,
    QuizSubmitResponse,
)
from app.modules.audit.service import AuditService
from app.shared.enums.identity import RoleCode
from app.shared.utils.datetime_utils import utc_now

ADMIN_ROLES = {RoleCode.ADMIN.value, RoleCode.SUPER_ADMIN.value}
PASSING_QUIZ_PCT = 70
logger = logging.getLogger(__name__)


def is_admin_roles(roles: frozenset[str] | set[str]) -> bool:
    return bool(set(roles) & ADMIN_ROLES)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or f"course-{uuid4().hex[:8]}"


def _course_load_options():
    return (
        selectinload(Course.modules)
        .selectinload(CourseModule.lessons)
        .selectinload(Lesson.sections),
        selectinload(Course.modules)
        .selectinload(CourseModule.lessons)
        .selectinload(Lesson.practice),
        selectinload(Course.modules)
        .selectinload(CourseModule.lessons)
        .selectinload(Lesson.quiz_questions),
    )


def serialize_course_detail(course: Course, *, include_answers: bool) -> CourseDetailRead:
    modules_out: list[CourseModuleRead] = []
    for mod in course.modules:
        lessons_out: list[LessonRead] = []
        for les in mod.lessons:
            quiz_items = [
                QuizQuestionAdminRead.model_validate(q)
                if include_answers
                else QuizQuestionPublicRead.model_validate(q)
                for q in les.quiz_questions
            ]
            lessons_out.append(
                LessonRead(
                    id=les.id,
                    position=les.position,
                    title=les.title,
                    type=les.type,
                    duration_minutes=les.duration_minutes,
                    summary=les.summary,
                    content=les.content,
                    download_name=les.download_name,
                    media_key=les.media_key,
                    pdf_page_range=les.pdf_page_range,
                    pdf_source_text=les.pdf_source_text,
                    key_takeaways=list(les.key_takeaways or []),
                    sections=[LessonSectionRead.model_validate(s) for s in les.sections],
                    practice=LessonPracticeRead.model_validate(les.practice) if les.practice else None,
                    quiz_questions=quiz_items,
                )
            )
        modules_out.append(
            CourseModuleRead(
                id=mod.id,
                position=mod.position,
                title=mod.title,
                lessons=lessons_out,
            )
        )

    summary = CourseSummaryRead.model_validate(course)
    return CourseDetailRead(**summary.model_dump(), modules=modules_out)


class AcademyService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._audit = AuditService(db)

    def _unique_slug(self, base: str, *, exclude_course_id: UUID | None = None) -> str:
        candidate = _slugify(base)
        counter = 1
        while True:
            query = select(Course.id).where(Course.slug == candidate)
            if exclude_course_id is not None:
                query = query.where(Course.id != exclude_course_id)
            if self._db.scalar(query) is None:
                return candidate
            counter += 1
            candidate = f"{_slugify(base)}-{counter}"

    def _apply_course_tree(self, course: Course, modules_input: list[CourseModuleInput]) -> None:
        course.modules.clear()
        self._db.flush()

        total_lessons = 0
        total_minutes = 0

        for mod_pos, mod_in in enumerate(modules_input, start=1):
            module = CourseModule(position=mod_pos, title=mod_in.title)
            for les_pos, les_in in enumerate(mod_in.lessons, start=1):
                lesson = Lesson(
                    position=les_pos,
                    title=les_in.title,
                    type=les_in.type,
                    duration_minutes=les_in.duration_minutes,
                    summary=les_in.summary,
                    content=les_in.content,
                    download_name=les_in.download_name,
                    media_key=les_in.media_key,
                    pdf_page_range=les_in.pdf_page_range,
                    pdf_source_text=les_in.pdf_source_text,
                    key_takeaways=list(les_in.key_takeaways),
                )
                for sec_pos, sec_in in enumerate(les_in.sections, start=1):
                    lesson.sections.append(
                        LessonSection(
                            position=sec_pos,
                            heading=sec_in.heading,
                            paragraphs=list(sec_in.paragraphs),
                            callout=sec_in.callout,
                            example=sec_in.example,
                        )
                    )
                if les_in.practice is not None:
                    lesson.practice = LessonPractice(
                        prompt=les_in.practice.prompt,
                        task_type=les_in.practice.task_type,
                        hint=les_in.practice.hint,
                        model_answer=les_in.practice.model_answer,
                    )
                for q_pos, q_in in enumerate(les_in.quiz_questions, start=1):
                    lesson.quiz_questions.append(
                        QuizQuestion(
                            position=q_pos,
                            prompt=q_in.prompt,
                            options=list(q_in.options),
                            correct_index=q_in.correct_index,
                            explanation=q_in.explanation,
                            level=q_in.level,
                            skill=q_in.skill,
                            audio_script=q_in.audio_script,
                        )
                    )
                module.lessons.append(lesson)
                total_lessons += 1
                total_minutes += les_in.duration_minutes
            course.modules.append(module)

        course.lessons_count = total_lessons
        course.duration_hours = max(1.0, round(total_minutes / 60, 1)) if total_minutes > 0 else 1.0

    def list_courses(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        level: str | None = None,
        category: str | None = None,
        search: str | None = None,
        featured: bool | None = None,
        status: str | None = None,
        is_admin: bool = False,
        instructor_id: UUID | None = None,
    ) -> tuple[list[Course], int]:
        stmt = select(Course)
        if not is_admin:
            if instructor_id is None:
                stmt = stmt.where(Course.status == "published")
            else:
                stmt = stmt.where(
                    or_(Course.status == "published", Course.instructor_id == instructor_id)
                )
        elif status:
            stmt = stmt.where(Course.status == status)

        if level:
            stmt = stmt.where(Course.level == level)
        if category:
            stmt = stmt.where(Course.category == category)
        if featured is not None:
            stmt = stmt.where(Course.featured == featured)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Course.title.ilike(pattern),
                    Course.subtitle.ilike(pattern),
                    Course.description.ilike(pattern),
                )
            )

        total = self._db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = list(
            self._db.scalars(
                stmt.order_by(Course.updated_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def get_course_by_id_or_slug(
        self,
        identifier: str,
        *,
        include_unpublished: bool = False,
        instructor_id: UUID | None = None,
    ) -> Course:
        stmt = select(Course).options(*_course_load_options())
        parsed_uuid: UUID | None = None
        try:
            parsed_uuid = UUID(identifier)
        except ValueError:
            parsed_uuid = None

        if parsed_uuid is not None:
            stmt = stmt.where(or_(Course.id == parsed_uuid, Course.slug == identifier))
        else:
            stmt = stmt.where(Course.slug == identifier)

        course = self._db.scalar(stmt)
        if course is None:
            raise NotFoundException("Course not found", code="COURSE_NOT_FOUND")
        is_published = course.status == "published"
        is_owner = instructor_id is not None and course.instructor_id == instructor_id
        if not include_unpublished and not is_published and not is_owner:
            raise NotFoundException("Course not found", code="COURSE_NOT_FOUND")
        return course

    def create_course(self, payload: CourseCreate, *, actor_id: UUID, is_admin: bool) -> Course:
        effective_status = payload.status if is_admin else "pending"
        course = Course(
            slug=self._unique_slug(payload.slug or payload.title),
            title=payload.title,
            subtitle=payload.subtitle,
            description=payload.description,
            level=payload.level,
            category=payload.category,
            instructor_id=actor_id,
            price_usd=payload.price_usd,
            language=payload.language,
            image_url=payload.image_url,
            cover_tone=payload.cover_tone,
            featured=payload.featured if is_admin else False,
            objectives=list(payload.objectives),
            prerequisites=list(payload.prerequisites),
            status=effective_status,
        )
        self._db.add(course)
        self._db.flush()
        self._apply_course_tree(course, payload.modules)
        self._audit.record(
            action="COURSE_CREATED",
            actor_id=actor_id,
            target_type="course",
            target_id=str(course.id),
            metadata={"slug": course.slug, "status": course.status},
        )
        self._db.commit()
        return self.get_course_by_id_or_slug(str(course.id), include_unpublished=True)

    def update_course(
        self,
        course_id: UUID,
        payload: CourseUpdate,
        *,
        actor_id: UUID,
        is_admin: bool,
    ) -> Course:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=True)
        if not is_admin:
            if course.instructor_id != actor_id:
                raise ForbiddenException(
                    "You can only manage courses assigned to your account",
                    code="COURSE_OWNER_REQUIRED",
                )
            if course.status not in {"draft", "pending", "published"}:
                raise ForbiddenException(
                    "This course is not available for instructor editing",
                    code="COURSE_STATUS_RESTRICTED",
                )
            if payload.status == "published":
                raise ForbiddenException(
                    "Only an administrator can publish a course",
                    code="COURSE_MODERATION_REQUIRED",
                )

        course.title = payload.title
        if payload.slug and payload.slug != course.slug:
            course.slug = self._unique_slug(payload.slug, exclude_course_id=course.id)
        course.subtitle = payload.subtitle
        course.description = payload.description
        course.level = payload.level
        course.category = payload.category
        course.price_usd = payload.price_usd
        course.language = payload.language
        course.image_url = payload.image_url
        course.cover_tone = payload.cover_tone
        if is_admin:
            course.featured = payload.featured
        course.objectives = list(payload.objectives)
        course.prerequisites = list(payload.prerequisites)
        if is_admin:
            course.status = payload.status
        elif course.status == "published":
            course.status = "pending"
        else:
            course.status = payload.status
        self._apply_course_tree(course, payload.modules)
        course.updated_at = utc_now()
        self._audit.record(
            action="COURSE_UPDATED",
            actor_id=actor_id,
            target_type="course",
            target_id=str(course.id),
            metadata={"lessons_count": course.lessons_count, "duration_hours": course.duration_hours},
        )
        self._db.commit()
        return self.get_course_by_id_or_slug(str(course.id), include_unpublished=True)

    def update_course_status(self, course_id: UUID, status: str, *, actor_id: UUID) -> Course:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=True)
        course.status = status
        course.updated_at = utc_now()
        self._audit.record(
            action="COURSE_STATUS_UPDATED",
            actor_id=actor_id,
            target_type="course",
            target_id=str(course.id),
            metadata={"status": status},
        )
        self._db.commit()
        return self.get_course_by_id_or_slug(str(course.id), include_unpublished=True)

    def delete_course(self, course_id: UUID, *, actor_id: UUID) -> None:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=True)
        self._audit.record(
            action="COURSE_DELETED",
            actor_id=actor_id,
            target_type="course",
            target_id=str(course.id),
            metadata={"slug": course.slug},
        )
        self._db.delete(course)
        self._db.commit()

    def create_pdf_import_job(
        self,
        *,
        file_name: str,
        pdf_bytes: bytes,
        target_level: str,
        auto_structure: bool,
        actor_id: UUID,
        storage: SupabaseStorageClient,
    ) -> PdfImportJob:
        safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "-", file_name).strip("-") or "course.pdf"
        object_key = f"courses/{uuid4().hex}-{safe_name}"

        storage.upload_pdf(object_key, pdf_bytes, upsert=False)
        job = PdfImportJob(
            file_key=object_key,
            file_name=file_name,
            target_level=target_level,
            auto_structure=auto_structure,
            status="queued",
            created_by=actor_id,
        )
        try:
            self._db.add(job)
            self._db.flush()
            self._audit.record(
                action="COURSE_PDF_IMPORT_QUEUED",
                actor_id=actor_id,
                target_type="pdf_import_job",
                target_id=str(job.id),
                metadata={"file_key": object_key, "target_level": target_level},
            )
            self._db.commit()
            self._db.refresh(job)
            return job
        except Exception:
            self._db.rollback()
            try:
                storage.delete_object(object_key)
            except Exception:
                logger.exception("Could not clean up uploaded PDF after job creation failed")
            raise

    @staticmethod
    def _parsed_modules_to_input(parsed: dict) -> list[CourseModuleInput]:
        return [
            CourseModuleInput.model_validate(
                {
                    "title": module_data["title"],
                    "lessons": [
                        {
                            "title": lesson_data["title"],
                            "type": lesson_data["type"],
                            "durationMinutes": lesson_data["durationMinutes"],
                            "summary": lesson_data.get("summary"),
                            "content": lesson_data.get("content"),
                            "pdfPageRange": lesson_data.get("pdfPageRange"),
                            "pdfSourceText": lesson_data.get("pdfSourceText"),
                            "keyTakeaways": lesson_data.get("keyTakeaways", []),
                            "sections": lesson_data.get("sections", []),
                            "practice": lesson_data.get("practice"),
                            "quizQuestions": [
                                {
                                    "prompt": question["prompt"],
                                    "options": question["options"],
                                    "correctIndex": question["correctIndex"],
                                    "explanation": question.get("explanation"),
                                    "level": question.get("level"),
                                    "skill": question.get("skill"),
                                    "audioScript": question.get("audioScript"),
                                }
                                for question in lesson_data.get("quizQuestions", [])
                            ],
                        }
                        for lesson_data in module_data.get("lessons", [])
                    ],
                }
            )
            for module_data in parsed.get("modules", [])
        ]

    def mark_pdf_import_dispatch_failed(
        self,
        job_id: UUID,
        *,
        storage: SupabaseStorageClient,
    ) -> PdfImportJob:
        self._db.execute(
            update(PdfImportJob)
            .where(PdfImportJob.id == job_id, PdfImportJob.status == "queued")
            .values(
                status="failed",
                error_message="PDF import worker is unavailable; retry the import later.",
                completed_at=utc_now(),
                processing_started_at=None,
            )
        )
        self._db.commit()
        job = self.get_import_job(job_id)
        if job.status == "failed":
            try:
                storage.delete_object(job.file_key)
            except Exception:
                logger.exception("Could not clean up PDF after worker dispatch failed")
        return job

    def process_pdf_import_job(
        self,
        job_id: UUID,
        *,
        storage: SupabaseStorageClient,
        pdf_bytes: bytes | None = None,
    ) -> PdfImportJob:
        now = utc_now()
        stale_before = now - timedelta(seconds=get_settings().PDF_IMPORT_STALE_AFTER_SECONDS)
        claim = self._db.execute(
            update(PdfImportJob)
            .where(
                PdfImportJob.id == job_id,
                or_(
                    PdfImportJob.status == "queued",
                    and_(
                        PdfImportJob.status == "processing",
                        or_(
                            PdfImportJob.processing_started_at.is_(None),
                            PdfImportJob.processing_started_at < stale_before,
                        ),
                    ),
                ),
            )
            .values(status="processing", processing_started_at=now)
            .returning(PdfImportJob.id)
        )
        if claim.scalar_one_or_none() is None:
            self._db.rollback()
            return self.get_import_job(job_id)

        self._db.commit()
        job = self.get_import_job(job_id)
        try:
            source_bytes = pdf_bytes if pdf_bytes is not None else storage.download_pdf(job.file_key)
            parsed = parse_pdf_to_course_draft(
                source_bytes,
                file_name=job.file_name,
                target_level=job.target_level,
                auto_structure=job.auto_structure,
            )
            course = Course(
                slug=self._unique_slug(parsed["suggestedTitle"]),
                title=parsed["suggestedTitle"],
                subtitle=f"Cours importé depuis {job.file_name}",
                description=f"Brouillon généré automatiquement ({parsed['totalPages']} pages).",
                level=job.target_level,
                category="PDF Import",
                instructor_id=job.created_by,
                price_usd=Decimal("0.00"),
                language="fr",
                objectives=parsed.get("objectives", []),
                prerequisites=[],
                source_pdf_name=job.file_name,
                source_pdf_key=job.file_key,
                source_pdf_pages=parsed["totalPages"],
                status="draft",
            )
            self._db.add(course)
            self._db.flush()
            self._apply_course_tree(course, self._parsed_modules_to_input(parsed))

            job.course_id = course.id
            job.total_pages = parsed["totalPages"]
            job.parsed_result = parsed
            job.status = "completed"
            job.completed_at = utc_now()
            job.processing_started_at = None

            self._audit.record(
                action="COURSE_PDF_IMPORTED",
                actor_id=job.created_by,
                target_type="pdf_import_job",
                target_id=str(job.id),
                metadata={
                    "course_id": str(course.id),
                    "file_key": job.file_key,
                    "total_pages": parsed["totalPages"],
                },
            )
            self._db.commit()
            self._db.refresh(job)
            return job
        except Exception:
            self._db.rollback()
            job = self._db.get(PdfImportJob, job_id)
            if job is None:
                raise NotFoundException("PDF import job not found", code="IMPORT_JOB_NOT_FOUND")
            job.status = "failed"
            job.error_message = "PDF import failed; verify that the file is a valid, readable PDF."
            job.completed_at = utc_now()
            job.processing_started_at = None
            self._db.commit()
            logger.exception("PDF import processing failed", extra={"job_id": str(job_id)})
            return job

    def get_import_job(self, job_id: UUID) -> PdfImportJob:
        job = self._db.get(PdfImportJob, job_id)
        if job is None:
            raise NotFoundException("PDF import job not found", code="IMPORT_JOB_NOT_FOUND")
        return job

    def _is_enrolled(self, user_id: UUID, course_id: UUID) -> bool:
        return (
            self._db.scalar(
                select(Enrollment.id).where(
                    Enrollment.user_id == user_id,
                    Enrollment.course_id == course_id,
                )
            )
            is not None
        )

    def _ensure_course_access(self, user_id: UUID, course_id: UUID, *, is_admin: bool) -> None:
        if not is_admin and not self._is_enrolled(user_id, course_id):
            raise ForbiddenException(
                "You must be enrolled in this course to access this resource",
                code="ENROLLMENT_REQUIRED",
            )

    def get_source_pdf_url(
        self,
        course_id: UUID,
        *,
        user_id: UUID,
        is_admin: bool,
        storage: SupabaseStorageClient,
        expires_in: int = 900,
    ) -> tuple[str, str | None]:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=is_admin)
        self._ensure_course_access(user_id, course.id, is_admin=is_admin)
        if not course.source_pdf_key:
            raise NotFoundException("Course has no source PDF attached", code="SOURCE_PDF_NOT_FOUND")
        url = storage.create_signed_url(course.source_pdf_key, expires_in=expires_in)
        return url, course.source_pdf_name

    def enroll(self, course_id: UUID, *, user_id: UUID, is_admin: bool) -> Enrollment:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=is_admin)
        existing = self._db.scalar(
            select(Enrollment).where(
                Enrollment.user_id == user_id,
                Enrollment.course_id == course.id,
            )
        )
        if existing is not None:
            return existing

        if course.price_usd > Decimal("0.00") and not is_admin:
            raise ForbiddenException(
                "Purchase this course before enrolling",
                code="COURSE_PURCHASE_REQUIRED",
            )

        enrollment = Enrollment(user_id=user_id, course_id=course.id)
        self._db.add(enrollment)
        course.enrolled_count = (course.enrolled_count or 0) + 1
        self._db.add(
            UserActivity(
                user_id=user_id,
                text=f"Inscrit au cours « {course.title} »",
                icon="book",
            )
        )
        self._db.commit()
        self._db.refresh(enrollment)
        return enrollment

    def _get_lesson_with_course(self, lesson_id: UUID) -> tuple[Lesson, Course]:
        lesson = self._db.scalar(
            select(Lesson)
            .options(selectinload(Lesson.quiz_questions), selectinload(Lesson.module).selectinload(CourseModule.course))
            .where(Lesson.id == lesson_id)
        )
        if lesson is None:
            raise NotFoundException("Lesson not found", code="LESSON_NOT_FOUND")
        return lesson, lesson.module.course

    def get_learn_state(
        self,
        course_id: UUID,
        *,
        user_id: UUID,
        is_admin: bool,
    ) -> tuple[Course, dict[str, dict], int]:
        course = self.get_course_by_id_or_slug(str(course_id), include_unpublished=is_admin)
        self._ensure_course_access(user_id, course.id, is_admin=is_admin)

        lesson_ids = [les.id for mod in course.modules for les in mod.lessons]
        progress_map: dict[UUID, LessonProgress] = {}
        practice_map: dict[UUID, LessonPracticeSubmission] = {}
        if lesson_ids:
            for p in self._db.scalars(
                select(LessonProgress).where(
                    LessonProgress.user_id == user_id,
                    LessonProgress.lesson_id.in_(lesson_ids),
                )
            ).all():
                progress_map[p.lesson_id] = p
            for s in self._db.scalars(
                select(LessonPracticeSubmission).where(
                    LessonPracticeSubmission.user_id == user_id,
                    LessonPracticeSubmission.lesson_id.in_(lesson_ids),
                )
            ).all():
                practice_map[s.lesson_id] = s

        states: dict[str, dict] = {}
        completed_count = 0
        for lid in lesson_ids:
            prog = progress_map.get(lid)
            prac = practice_map.get(lid)
            completed = bool(prog and prog.completed)
            if completed:
                completed_count += 1
            states[str(lid)] = {
                "lesson_id": lid,
                "completed": completed,
                "best_quiz_score_pct": prog.best_quiz_score_pct if prog else None,
                "practice_answer_text": prac.answer_text if prac else None,
            }

        pct = round((completed_count / len(lesson_ids)) * 100) if lesson_ids else 0
        return course, states, pct

    def set_lesson_progress(
        self,
        lesson_id: UUID,
        *,
        user_id: UUID,
        completed: bool,
        is_admin: bool,
    ) -> LessonProgress:
        lesson, course = self._get_lesson_with_course(lesson_id)
        self._ensure_course_access(user_id, course.id, is_admin=is_admin)

        prog = self._db.scalar(
            select(LessonProgress).where(
                LessonProgress.user_id == user_id,
                LessonProgress.lesson_id == lesson.id,
            )
        )
        if prog is None:
            prog = LessonProgress(user_id=user_id, lesson_id=lesson.id)
            self._db.add(prog)

        prog.completed = completed
        prog.completed_at = utc_now() if completed else None
        if completed:
            self._db.add(
                UserActivity(
                    user_id=user_id,
                    text=f"Leçon terminée : « {lesson.title} »",
                    icon="check",
                )
            )
        self._db.commit()
        self._db.refresh(prog)
        return prog

    def save_practice_submission(
        self,
        lesson_id: UUID,
        *,
        user_id: UUID,
        answer_text: str,
        is_admin: bool,
    ) -> LessonPracticeSubmission:
        lesson, course = self._get_lesson_with_course(lesson_id)
        self._ensure_course_access(user_id, course.id, is_admin=is_admin)

        sub = self._db.scalar(
            select(LessonPracticeSubmission).where(
                LessonPracticeSubmission.user_id == user_id,
                LessonPracticeSubmission.lesson_id == lesson.id,
            )
        )
        if sub is None:
            sub = LessonPracticeSubmission(user_id=user_id, lesson_id=lesson.id, answer_text=answer_text)
            self._db.add(sub)
        else:
            sub.answer_text = answer_text
            sub.updated_at = utc_now()

        self._db.commit()
        self._db.refresh(sub)
        return sub

    def submit_lesson_quiz(
        self,
        lesson_id: UUID,
        *,
        user_id: UUID,
        answers: dict[str, int],
        is_admin: bool,
    ) -> QuizSubmitResponse:
        lesson, course = self._get_lesson_with_course(lesson_id)
        self._ensure_course_access(user_id, course.id, is_admin=is_admin)

        questions = lesson.quiz_questions
        if not questions:
            raise ConflictException("This lesson has no quiz questions", code="NO_QUIZ_QUESTIONS")

        question_ids = {str(question.id) for question in questions}
        unknown_question_ids = set(answers) - question_ids
        if unknown_question_ids:
            raise AppException(
                "Answers contain questions that do not belong to this lesson",
                code="INVALID_QUIZ_ANSWER",
                details={"questionIds": sorted(unknown_question_ids)},
                status_code=422,
            )

        score = 0
        results: list[QuizQuestionResult] = []
        for q in questions:
            selected = answers.get(str(q.id))
            if selected is not None and selected >= len(q.options):
                raise AppException(
                    "Selected option does not exist",
                    code="INVALID_QUIZ_ANSWER",
                    details={"questionId": str(q.id)},
                    status_code=422,
                )
            correct = selected is not None and selected == q.correct_index
            if correct:
                score += 1
            results.append(
                QuizQuestionResult(
                    question_id=str(q.id),
                    selected_index=selected,
                    correct_index=q.correct_index,
                    correct=correct,
                    explanation=q.explanation,
                )
            )

        total = len(questions)
        percentage = round((score / total) * 100)
        passed = percentage >= PASSING_QUIZ_PCT

        prog = self._db.scalar(
            select(LessonProgress).where(
                LessonProgress.user_id == user_id,
                LessonProgress.lesson_id == lesson.id,
            )
        )
        if prog is None:
            prog = LessonProgress(user_id=user_id, lesson_id=lesson.id)
            self._db.add(prog)

        if prog.best_quiz_score_pct is None or percentage > prog.best_quiz_score_pct:
            prog.best_quiz_score_pct = percentage

        if passed:
            prog.completed = True
            prog.completed_at = prog.completed_at or utc_now()
            self._db.add(
                UserActivity(
                    user_id=user_id,
                    text=f"Quiz validé ({percentage} %) : « {lesson.title} »",
                    icon="award",
                )
            )

        self._db.commit()
        return QuizSubmitResponse(
            score=score,
            total=total,
            percentage=percentage,
            lesson_completed=bool(prog.completed),
            results=results,
        )

    def get_dashboard(self, user_id: UUID) -> dict:
        enrollments = list(
            self._db.scalars(
                select(Enrollment)
                .where(Enrollment.user_id == user_id)
                .order_by(Enrollment.enrolled_at.desc())
            ).all()
        )
        completed_lessons_count = (
            self._db.scalar(
                select(func.count()).where(
                    LessonProgress.user_id == user_id,
                    LessonProgress.completed.is_(True),
                )
            )
            or 0
        )
        favorites_count = (
            self._db.scalar(select(func.count()).where(Favorite.user_id == user_id)) or 0
        )
        unread_notifications_count = (
            self._db.scalar(
                select(func.count()).where(
                    Notification.user_id == user_id,
                    Notification.read.is_(False),
                )
            )
            or 0
        )

        enrolled_courses: list[dict] = []
        for enr in enrollments:
            course = self._db.scalar(
                select(Course).options(*_course_load_options()).where(Course.id == enr.course_id)
            )
            if course is None:
                continue
            lesson_ids = [les.id for mod in course.modules for les in mod.lessons]
            completed_in_course = 0
            if lesson_ids:
                completed_in_course = (
                    self._db.scalar(
                        select(func.count()).where(
                            LessonProgress.user_id == user_id,
                            LessonProgress.lesson_id.in_(lesson_ids),
                            LessonProgress.completed.is_(True),
                        )
                    )
                    or 0
                )
            total_lessons = len(lesson_ids)
            pct = round((completed_in_course / total_lessons) * 100) if total_lessons else 0
            enrolled_courses.append(
                {
                    "course": CourseSummaryRead.model_validate(course),
                    "completed_lessons": completed_in_course,
                    "total_lessons": total_lessons,
                    "completion_pct": pct,
                    "enrolled_at": enr.enrolled_at,
                }
            )

        activities = list(
            self._db.scalars(
                select(UserActivity)
                .where(UserActivity.user_id == user_id)
                .order_by(UserActivity.created_at.desc())
                .limit(20)
            ).all()
        )
        return {
            "enrolled_courses_count": len(enrolled_courses),
            "completed_lessons_count": completed_lessons_count,
            "favorites_count": favorites_count,
            "unread_notifications_count": unread_notifications_count,
            "enrolled_courses": enrolled_courses,
            "recent_activities": activities,
        }

    def list_favorites(self, user_id: UUID) -> list[Favorite]:
        return list(
            self._db.scalars(
                select(Favorite)
                .where(Favorite.user_id == user_id)
                .order_by(Favorite.created_at.desc())
            ).all()
        )

    def add_favorite(self, user_id: UUID, payload: FavoriteCreate) -> Favorite:
        existing = self._db.get(Favorite, (user_id, payload.target_id, payload.target_type))
        if existing is not None:
            return existing
        fav = Favorite(
            user_id=user_id,
            target_id=payload.target_id,
            target_type=payload.target_type,
        )
        self._db.add(fav)
        self._db.commit()
        self._db.refresh(fav)
        return fav

    def remove_favorite(self, user_id: UUID, target_id: str, target_type: str) -> None:
        existing = self._db.get(Favorite, (user_id, target_id, target_type))
        if existing is not None:
            self._db.delete(existing)
            self._db.commit()

    def list_calendar_events(self, user_id: UUID) -> list[CalendarEvent]:
        return list(
            self._db.scalars(
                select(CalendarEvent)
                .where(or_(CalendarEvent.user_id == user_id, CalendarEvent.user_id.is_(None)))
                .order_by(CalendarEvent.date.asc())
            ).all()
        )

    def create_calendar_event(self, user_id: UUID, payload: CalendarEventCreate) -> CalendarEvent:
        event = CalendarEvent(
            user_id=user_id,
            title=payload.title,
            date=payload.date,
            time=payload.time,
            type=payload.type,
            instructor=payload.instructor,
        )
        self._db.add(event)
        self._db.commit()
        self._db.refresh(event)
        return event

    def list_notifications(self, user_id: UUID) -> list[Notification]:
        return list(
            self._db.scalars(
                select(Notification)
                .where(Notification.user_id == user_id)
                .order_by(Notification.created_at.desc())
            ).all()
        )

    def mark_notification_read(self, user_id: UUID, notification_id: UUID) -> Notification:
        notif = self._db.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if notif is None:
            raise NotFoundException("Notification not found", code="NOTIFICATION_NOT_FOUND")
        notif.read = True
        self._db.commit()
        self._db.refresh(notif)
        return notif

    def mark_all_notifications_read(self, user_id: UUID) -> int:
        items = list(
            self._db.scalars(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.read.is_(False),
                )
            ).all()
        )
        for item in items:
            item.read = True
        self._db.commit()
        return len(items)

