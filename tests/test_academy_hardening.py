from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.academy.models import Course, CourseModule, Lesson, QuizQuestion
from app.modules.users.models import Profile
from app.shared.enums.identity import AccountStatus, RoleCode


def _create_course(
    db: Session,
    *,
    price_usd: Decimal = Decimal("0.00"),
    status: str = "published",
    instructor_id: UUID | None = None,
) -> tuple[Course, Lesson, QuizQuestion]:
    question = QuizQuestion(
        position=1,
        prompt="Choose the correct answer",
        options=["wrong", "right"],
        correct_index=1,
        explanation="The second option is correct.",
    )
    lesson = Lesson(
        position=1,
        title="Lesson one",
        type="reading",
        duration_minutes=45,
        quiz_questions=[question],
    )
    module = CourseModule(position=1, title="Module one", lessons=[lesson])
    course = Course(
        slug=f"course-{uuid4().hex}",
        title="Test course",
        level="B1",
        category="General",
        price_usd=price_usd,
        language="en",
        status=status,
        instructor_id=instructor_id,
        modules=[module],
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    db.refresh(lesson)
    db.refresh(question)
    return course, lesson, question


def test_public_course_never_exposes_quiz_answer_key(
    client: TestClient,
    test_db_session: Session,
) -> None:
    course, _, question = _create_course(test_db_session)

    response = client.get(f"/api/v1/courses/{course.slug}")

    assert response.status_code == 200
    body = response.json()
    serialized_question = body["modules"][0]["lessons"][0]["quizQuestions"][0]
    assert serialized_question["id"] == str(question.id)
    assert "correctIndex" not in serialized_question
    assert "explanation" not in serialized_question


def test_optional_auth_rejects_invalid_token_and_suspended_user(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    course, _, _ = _create_course(test_db_session)

    malformed = client.get(
        f"/api/v1/courses/{course.slug}",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert malformed.status_code == 401

    suspended_id = uuid4()
    profile = seed_user_with_role(suspended_id, RoleCode.LEARNER)
    profile.account_status = AccountStatus.SUSPENDED.value
    test_db_session.commit()
    suspended = client.get(
        f"/api/v1/courses/{course.slug}",
        headers={"Authorization": f"Bearer {make_token(user_id=suspended_id)}"},
    )
    assert suspended.status_code == 403
    assert suspended.json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_paid_course_cannot_be_enrolled_without_purchase(
    client: TestClient,
    make_token,
    test_db_session: Session,
) -> None:
    learner_id = uuid4()
    test_db_session.add(Profile(id=learner_id, email=f"{learner_id}@yekola.test"))
    course, _, _ = _create_course(test_db_session, price_usd=Decimal("19.99"))

    response = client.post(
        f"/api/v1/courses/{course.id}/enroll",
        headers={"Authorization": f"Bearer {make_token(user_id=learner_id)}"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "COURSE_PURCHASE_REQUIRED"


def test_quiz_rejects_foreign_question_and_out_of_range_option(
    client: TestClient,
    make_token,
    test_db_session: Session,
) -> None:
    learner_id = uuid4()
    test_db_session.add(Profile(id=learner_id, email=f"{learner_id}@yekola.test"))
    test_db_session.commit()
    course, lesson, question = _create_course(test_db_session)
    headers = {"Authorization": f"Bearer {make_token(user_id=learner_id)}"}

    enrollment = client.post(f"/api/v1/courses/{course.id}/enroll", headers=headers)
    assert enrollment.status_code == 200

    wrong_question = client.post(
        f"/api/v1/lessons/{lesson.id}/quiz/submit",
        headers=headers,
        json={"answers": {str(uuid4()): 0}},
    )
    assert wrong_question.status_code == 422
    assert wrong_question.json()["error"]["code"] == "INVALID_QUIZ_ANSWER"

    invalid_option = client.post(
        f"/api/v1/lessons/{lesson.id}/quiz/submit",
        headers=headers,
        json={"answers": {str(question.id): 2}},
    )
    assert invalid_option.status_code == 422
    assert invalid_option.json()["error"]["code"] == "INVALID_QUIZ_ANSWER"


def test_quiz_pass_marks_lesson_complete_and_returns_feedback(
    client: TestClient,
    make_token,
    test_db_session: Session,
) -> None:
    learner_id = uuid4()
    test_db_session.add(Profile(id=learner_id, email=f"{learner_id}@yekola.test"))
    test_db_session.commit()
    course, lesson, question = _create_course(test_db_session)
    headers = {"Authorization": f"Bearer {make_token(user_id=learner_id)}"}
    assert client.post(f"/api/v1/courses/{course.id}/enroll", headers=headers).status_code == 200

    response = client.post(
        f"/api/v1/lessons/{lesson.id}/quiz/submit",
        headers=headers,
        json={"answers": {str(question.id): 1}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["percentage"] == 100
    assert body["lessonCompleted"] is True
    assert body["results"][0]["correctIndex"] == 1
    assert body["results"][0]["explanation"] == "The second option is correct."


def test_teacher_course_totals_are_derived_from_lesson_tree(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    teacher_id = uuid4()
    seed_user_with_role(teacher_id, RoleCode.TEACHER)
    response = client.post(
        "/api/v1/courses",
        headers={"Authorization": f"Bearer {make_token(user_id=teacher_id)}"},
        json={
            "title": "Server totals",
            "level": "B1",
            "modules": [
                {
                    "title": "Module",
                    "lessons": [
                        {"title": "One", "durationMinutes": 30},
                        {"title": "Two", "durationMinutes": 60},
                    ],
                }
            ],
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["lessonsCount"] == 2
    assert body["durationHours"] == 1.5
    assert body["status"] == "pending"


def test_teacher_can_edit_only_owned_course_and_published_edit_needs_review(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    owner_id = uuid4()
    other_teacher_id = uuid4()
    seed_user_with_role(owner_id, RoleCode.TEACHER)
    seed_user_with_role(other_teacher_id, RoleCode.TEACHER)
    course, _, _ = _create_course(
        test_db_session,
        status="published",
        instructor_id=owner_id,
    )
    owner_headers = {"Authorization": f"Bearer {make_token(user_id=owner_id)}"}
    other_headers = {"Authorization": f"Bearer {make_token(user_id=other_teacher_id)}"}
    payload = {
        "title": "Owner-edited course",
        "status": "pending",
        "modules": [{"title": "Revised module", "lessons": []}],
    }

    edited = client.put(f"/api/v1/courses/{course.id}", headers=owner_headers, json=payload)
    assert edited.status_code == 200
    assert edited.json()["status"] == "pending"
    own_detail = client.get(f"/api/v1/courses/{course.id}", headers=owner_headers)
    assert own_detail.status_code == 200
    assert own_detail.json()["status"] == "pending"

    foreign = client.put(f"/api/v1/courses/{course.id}", headers=other_headers, json=payload)
    assert foreign.status_code == 403
    assert foreign.json()["error"]["code"] == "COURSE_OWNER_REQUIRED"
    assert client.get(f"/api/v1/courses/{course.id}", headers=other_headers).status_code == 404

    publish_attempt = client.put(
        f"/api/v1/courses/{course.id}",
        headers=owner_headers,
        json={**payload, "status": "published"},
    )
    assert publish_attempt.status_code == 403
    assert publish_attempt.json()["error"]["code"] == "COURSE_MODERATION_REQUIRED"


def test_admin_can_publish_teacher_owned_course(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    owner_id = uuid4()
    admin_id = uuid4()
    seed_user_with_role(owner_id, RoleCode.TEACHER)
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    course, _, _ = _create_course(
        test_db_session,
        status="pending",
        instructor_id=owner_id,
    )
    response = client.patch(
        f"/api/v1/courses/{course.id}/status",
        headers={"Authorization": f"Bearer {make_token(user_id=admin_id)}"},
        json={"status": "published"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "published"