from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppException, ForbiddenException, UnauthorizedException
from app.core.security import SupabaseJWTVerifier
from app.infrastructure.database.session import get_db
from app.infrastructure.supabase.jwks import get_jwt_verifier
from app.infrastructure.supabase.storage import SupabaseStorageClient, get_storage_client
from app.modules.academy.schemas import (
    ActivityRead,
    CalendarEventCreate,
    CalendarEventRead,
    CamelPaginatedResponse,
    CourseCreate,
    CourseDetailRead,
    CourseLearnRead,
    CourseStatusUpdate,
    CourseSummaryRead,
    CourseUpdate,
    EnrolledCourseProgress,
    EnrollmentRead,
    FavoriteCreate,
    FavoriteRead,
    LearnerDashboardRead,
    LearnLessonState,
    LessonPracticeSubmissionRead,
    LessonPracticeSubmissionUpdate,
    LessonProgressRead,
    LessonProgressUpdate,
    NotificationRead,
    PdfImportJobRead,
    QuizSubmitRequest,
    QuizSubmitResponse,
    SignedUrlRead,
)
from app.modules.academy.service import AcademyService, is_admin_roles, serialize_course_detail
from app.modules.identity.dependencies import bearer_scheme, get_current_user, require_roles
from app.modules.identity.schemas import AuthenticatedUser
from app.modules.identity.service import IdentityService
from app.shared.enums.identity import AccountStatus, RoleCode
from app.workers.dispatcher import dispatch_pdf_import

router = APIRouter(tags=["Academy"])

MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024


def get_optional_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    verifier: SupabaseJWTVerifier = Depends(get_jwt_verifier),
    db: Session = Depends(get_db),
) -> AuthenticatedUser | None:
    authorization = request.headers.get("Authorization")
    if not authorization:
        return None
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedException("Invalid Authorization header", code="INVALID_TOKEN")

    claims = verifier.verify(credentials.credentials)
    profile, roles, permissions = IdentityService(db).sync_authenticated_user(
        claims=claims,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    if profile.account_status in {
        AccountStatus.SUSPENDED.value,
        AccountStatus.DEACTIVATED.value,
    }:
        raise ForbiddenException(
            f"Account is {profile.account_status.lower()}",
            code="ACCOUNT_DISABLED",
        )
    return AuthenticatedUser(
        user_id=profile.id,
        email=profile.email,
        email_verified=profile.email_verified,
        account_status=profile.account_status,
        roles=frozenset(roles),
        permissions=frozenset(permissions),
        session_id=claims.session_id,
    )


# --- 6.2 Academy & Pipeline Cours PDF ---


@router.get("/courses", response_model=CamelPaginatedResponse[CourseSummaryRead])
def list_courses(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
    level: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    featured: bool | None = Query(default=None),
    course_status: str | None = Query(default=None, alias="status"),
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> CamelPaginatedResponse[CourseSummaryRead]:
    admin = current_user is not None and is_admin_roles(current_user.roles)
    instructor_id = (
        current_user.user_id
        if current_user is not None and RoleCode.TEACHER.value in current_user.roles
        else None
    )
    items, total = AcademyService(db).list_courses(
        page=page,
        page_size=page_size,
        level=level,
        category=category,
        search=search,
        featured=featured,
        status=course_status,
        is_admin=admin,
        instructor_id=instructor_id,
    )
    return CamelPaginatedResponse(
        items=[CourseSummaryRead.model_validate(c) for c in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/courses/{course_id_or_slug}", response_model=CourseDetailRead)
def get_course(
    course_id_or_slug: str,
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> CourseDetailRead:
    admin = current_user is not None and is_admin_roles(current_user.roles)
    instructor_id = (
        current_user.user_id
        if current_user is not None and RoleCode.TEACHER.value in current_user.roles
        else None
    )
    course = AcademyService(db).get_course_by_id_or_slug(
        course_id_or_slug,
        include_unpublished=admin,
        instructor_id=instructor_id,
    )
    is_owner = instructor_id is not None and course.instructor_id == instructor_id
    return serialize_course_detail(course, include_answers=admin or is_owner)


@router.post("/courses", response_model=CourseDetailRead, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    current_user: AuthenticatedUser = Depends(
        require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN, RoleCode.TEACHER)
    ),
    db: Session = Depends(get_db),
) -> CourseDetailRead:
    admin = is_admin_roles(current_user.roles)
    course = AcademyService(db).create_course(payload, actor_id=current_user.user_id, is_admin=admin)
    return serialize_course_detail(course, include_answers=admin)


@router.put("/courses/{course_id}", response_model=CourseDetailRead)
def update_course(
    course_id: UUID,
    payload: CourseUpdate,
    current_user: AuthenticatedUser = Depends(
        require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN, RoleCode.TEACHER)
    ),
    db: Session = Depends(get_db),
) -> CourseDetailRead:
    is_admin = is_admin_roles(current_user.roles)
    course = AcademyService(db).update_course(
        course_id,
        payload,
        actor_id=current_user.user_id,
        is_admin=is_admin,
    )
    return serialize_course_detail(course, include_answers=True)


@router.patch("/courses/{course_id}/status", response_model=CourseSummaryRead)
def update_course_status(
    course_id: UUID,
    payload: CourseStatusUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> CourseSummaryRead:
    course = AcademyService(db).update_course_status(
        course_id,
        payload.status,
        actor_id=current_user.user_id,
    )
    return CourseSummaryRead.model_validate(course)


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(
    course_id: UUID,
    current_user: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    AcademyService(db).delete_course(course_id, actor_id=current_user.user_id)


@router.post("/admin/courses/import-pdf", response_model=PdfImportJobRead)
async def import_course_pdf(
    response: Response,
    file: UploadFile = File(...),
    target_level: str = Form(default="B1", alias="targetLevel"),
    auto_structure: bool = Form(default=True, alias="autoStructure"),
    current_user: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    storage: SupabaseStorageClient = Depends(get_storage_client),
    db: Session = Depends(get_db),
) -> PdfImportJobRead:
    file_name = file.filename or "course.pdf"
    if not file_name.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise AppException(
            "Only PDF files are accepted",
            code="INVALID_FILE_TYPE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    pdf_bytes = await file.read(MAX_PDF_SIZE_BYTES + 1)
    if len(pdf_bytes) > MAX_PDF_SIZE_BYTES:
        raise AppException(
            "PDF file exceeds the 20 MB limit",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if b"%PDF-" not in pdf_bytes[:1024]:
        raise AppException(
            "The uploaded file is not a valid PDF",
            code="INVALID_PDF_FILE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    service = AcademyService(db)
    job = service.create_pdf_import_job(
        file_name=file_name,
        pdf_bytes=pdf_bytes,
        target_level=target_level,
        auto_structure=auto_structure,
        actor_id=current_user.user_id,
        storage=storage,
    )
    if get_settings().PDF_IMPORT_ASYNC_ENABLED:
        try:
            dispatch_pdf_import(job.id)
            response.status_code = status.HTTP_202_ACCEPTED
        except Exception:
            job = service.mark_pdf_import_dispatch_failed(job.id, storage=storage)
    else:
        job = service.process_pdf_import_job(
            job.id,
            storage=storage,
            pdf_bytes=pdf_bytes,
        )
    return PdfImportJobRead(
        job_id=job.id,
        course_id=job.course_id,
        file_name=job.file_name,
        target_level=job.target_level,
        auto_structure=job.auto_structure,
        status=job.status,
        total_pages=job.total_pages,
        parsed_result=job.parsed_result,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/admin/courses/import-jobs/{job_id}", response_model=PdfImportJobRead)
def get_import_job(
    job_id: UUID,
    _: AuthenticatedUser = Depends(require_roles(RoleCode.ADMIN, RoleCode.SUPER_ADMIN)),
    db: Session = Depends(get_db),
) -> PdfImportJobRead:
    job = AcademyService(db).get_import_job(job_id)
    return PdfImportJobRead(
        job_id=job.id,
        course_id=job.course_id,
        file_name=job.file_name,
        target_level=job.target_level,
        auto_structure=job.auto_structure,
        status=job.status,
        total_pages=job.total_pages,
        parsed_result=job.parsed_result,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/courses/{course_id}/source-pdf", response_model=SignedUrlRead)
def get_course_source_pdf(
    course_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    storage: SupabaseStorageClient = Depends(get_storage_client),
    db: Session = Depends(get_db),
) -> SignedUrlRead:
    expires_in = 900
    url, file_name = AcademyService(db).get_source_pdf_url(
        course_id,
        user_id=current_user.user_id,
        is_admin=is_admin_roles(current_user.roles),
        storage=storage,
        expires_in=expires_in,
    )
    return SignedUrlRead(url=url, expires_in=expires_in, file_name=file_name)


# --- 6.3 Apprentissage (Lecteur & Tableau de bord) ---


@router.post("/courses/{course_id}/enroll", response_model=EnrollmentRead)
def enroll_course(
    course_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnrollmentRead:
    enrollment = AcademyService(db).enroll(
        course_id,
        user_id=current_user.user_id,
        is_admin=is_admin_roles(current_user.roles),
    )
    return EnrollmentRead.model_validate(enrollment)


@router.get("/courses/{course_id}/learn", response_model=CourseLearnRead)
def learn_course(
    course_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CourseLearnRead:
    admin = is_admin_roles(current_user.roles)
    course, states, pct = AcademyService(db).get_learn_state(
        course_id,
        user_id=current_user.user_id,
        is_admin=admin,
    )
    return CourseLearnRead(
        course=serialize_course_detail(course, include_answers=False),
        lesson_states={k: LearnLessonState(**v) for k, v in states.items()},
        completion_pct=pct,
    )


@router.put("/lessons/{lesson_id}/progress", response_model=LessonProgressRead)
def update_lesson_progress(
    lesson_id: UUID,
    payload: LessonProgressUpdate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LessonProgressRead:
    prog = AcademyService(db).set_lesson_progress(
        lesson_id,
        user_id=current_user.user_id,
        completed=payload.completed,
        is_admin=is_admin_roles(current_user.roles),
    )
    return LessonProgressRead.model_validate(prog)


@router.put("/lessons/{lesson_id}/practice", response_model=LessonPracticeSubmissionRead)
def save_lesson_practice(
    lesson_id: UUID,
    payload: LessonPracticeSubmissionUpdate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LessonPracticeSubmissionRead:
    sub = AcademyService(db).save_practice_submission(
        lesson_id,
        user_id=current_user.user_id,
        answer_text=payload.answer_text,
        is_admin=is_admin_roles(current_user.roles),
    )
    return LessonPracticeSubmissionRead.model_validate(sub)


@router.post("/lessons/{lesson_id}/quiz/submit", response_model=QuizSubmitResponse)
def submit_lesson_quiz(
    lesson_id: UUID,
    payload: QuizSubmitRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QuizSubmitResponse:
    return AcademyService(db).submit_lesson_quiz(
        lesson_id,
        user_id=current_user.user_id,
        answers=payload.answers,
        is_admin=is_admin_roles(current_user.roles),
    )


@router.get("/learner/dashboard", response_model=LearnerDashboardRead)
def learner_dashboard(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LearnerDashboardRead:
    data = AcademyService(db).get_dashboard(current_user.user_id)
    return LearnerDashboardRead(
        enrolled_courses_count=data["enrolled_courses_count"],
        completed_lessons_count=data["completed_lessons_count"],
        favorites_count=data["favorites_count"],
        unread_notifications_count=data["unread_notifications_count"],
        enrolled_courses=[EnrolledCourseProgress(**item) for item in data["enrolled_courses"]],
        recent_activities=[ActivityRead.model_validate(a) for a in data["recent_activities"]],
    )


@router.get("/learner/favorites", response_model=list[FavoriteRead])
def list_favorites(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FavoriteRead]:
    items = AcademyService(db).list_favorites(current_user.user_id)
    return [FavoriteRead.model_validate(f) for f in items]


@router.post("/learner/favorites", response_model=FavoriteRead, status_code=status.HTTP_201_CREATED)
def add_favorite(
    payload: FavoriteCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FavoriteRead:
    fav = AcademyService(db).add_favorite(current_user.user_id, payload)
    return FavoriteRead.model_validate(fav)


@router.delete("/learner/favorites", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(
    target_id: str = Query(..., alias="targetId"),
    target_type: str = Query(..., alias="targetType"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    AcademyService(db).remove_favorite(current_user.user_id, target_id, target_type)


@router.get("/learner/calendar", response_model=list[CalendarEventRead])
def list_calendar(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CalendarEventRead]:
    events = AcademyService(db).list_calendar_events(current_user.user_id)
    return [CalendarEventRead.model_validate(e) for e in events]


@router.post("/learner/calendar", response_model=CalendarEventRead, status_code=status.HTTP_201_CREATED)
def create_calendar_event(
    payload: CalendarEventCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventRead:
    event = AcademyService(db).create_calendar_event(current_user.user_id, payload)
    return CalendarEventRead.model_validate(event)


@router.get("/learner/notifications", response_model=list[NotificationRead])
def list_notifications(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationRead]:
    items = AcademyService(db).list_notifications(current_user.user_id)
    return [NotificationRead.model_validate(n) for n in items]


@router.patch("/learner/notifications/read-all")
def mark_all_notifications_read(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    count = AcademyService(db).mark_all_notifications_read(current_user.user_id)
    return {"updated": count}


@router.patch("/learner/notifications/{notification_id}/read", response_model=NotificationRead)
def mark_notification_read(
    notification_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationRead:
    notif = AcademyService(db).mark_notification_read(current_user.user_id, notification_id)
    return NotificationRead.model_validate(notif)

