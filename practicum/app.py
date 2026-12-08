"""FastAPI application and its small JSON API."""

import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr, field_validator

from practicum import account_settings, assignment_audiences, db, groups, invitations, login_limits, sessions
from practicum.group_api import router_for
from practicum.export import submissions_csv
from practicum.passwords import hash_password, verify_login_password


BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "frontend"
SESSION_COOKIE_NAME = "practicum_session"


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    subject: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=10, max_length=5000)
    due_at: datetime | None = None
    group_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(default_factory=list, max_length=50)

    @field_validator("title", "subject", "description", mode="before")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        if not value.strip():
            raise ValueError("Поле не должно быть пустым")
        return value.strip()

    @field_validator("due_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Укажите часовой пояс срока сдачи")
        return value.astimezone(timezone.utc) if value is not None else None


class ArchiveUpdate(BaseModel):
    archived: bool


class SubmissionReview(BaseModel):
    review_status: Literal["pending", "accepted", "revision"]
    teacher_comment: str = Field(default="", max_length=2000)

    @field_validator("teacher_comment")
    @classmethod
    def trim_comment(cls, value: str) -> str:
        return value.strip()


class SubmissionCreate(BaseModel):
    student_name: str = Field(min_length=2, max_length=100)
    answer: str = Field(min_length=1, max_length=10000)

    @field_validator("student_name", "answer", mode="before")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        if not value.strip():
            raise ValueError("Поле не должно быть пустым")
        return value.strip()


class AccountRegistration(BaseModel):
    invitation: str | None = Field(default=None, max_length=128)
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=1024)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not 3 <= len(normalized) <= 80:
            raise ValueError("Имя пользователя должно содержать от 3 до 80 символов")
        if any(character.isspace() or ord(character) < 32 for character in normalized):
            raise ValueError("Имя пользователя не должно содержать пробелы")
        return normalized


class AccountLogin(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().casefold()


class PasswordChange(BaseModel):
    current_password: SecretStr
    new_password: SecretStr


def _secure_cookie_from_environment() -> bool:
    raw = os.getenv("SESSION_COOKIE_SECURE")
    if raw is None:
        return True
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError("SESSION_COOKIE_SECURE must be a boolean value")


def create_app(
    database_path: Path | None = None,
    teacher_key: str | None = None,
    session_cookie_secure: bool | None = None,
    registration_enabled: bool | None = None,
    anonymous_submissions_enabled: bool | None = None,
    legacy_teacher_key_enabled: bool | None = None,
    invitation_required: bool | None = None,
) -> FastAPI:
    storage = Path(database_path or os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "practicum.db")))
    secret = teacher_key if teacher_key is not None else os.getenv("TEACHER_KEY", "")
    secure_cookie = _secure_cookie_from_environment() if session_cookie_secure is None else session_cookie_secure
    if registration_enabled is None:
        registration_setting = os.getenv("STUDENT_REGISTRATION_ENABLED", "true").strip().lower()
        if registration_setting not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("STUDENT_REGISTRATION_ENABLED must be a boolean value")
        registration_enabled = registration_setting in {"true", "1", "yes", "on"}

    if anonymous_submissions_enabled is None:
        anonymous_setting = os.getenv("ANONYMOUS_SUBMISSIONS_ENABLED", "true").strip().lower()
        if anonymous_setting not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("ANONYMOUS_SUBMISSIONS_ENABLED must be a boolean value")
        anonymous_submissions_enabled = anonymous_setting in {"true", "1", "yes", "on"}

    if legacy_teacher_key_enabled is None:
        setting = os.getenv("LEGACY_TEACHER_KEY_ENABLED", "true").strip().lower()
        if setting not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("LEGACY_TEACHER_KEY_ENABLED must be a boolean value")
        legacy_teacher_key_enabled = setting in {"true", "1", "yes", "on"}

    if invitation_required is None:
        setting = os.getenv("STUDENT_INVITATION_REQUIRED", "false").strip().lower()
        if setting not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("STUDENT_INVITATION_REQUIRED must be a boolean value")
        invitation_required = setting in {"true", "1", "yes", "on"}

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        db.initialize_database(storage)
        groups.initialize(storage)
        assignment_audiences.initialize(storage)
        invitations.initialize(storage)
        yield

    application = FastAPI(title="Практикум", version="0.1.0", lifespan=lifespan)
    application.mount("/assets", StaticFiles(directory=str(PUBLIC_DIR)), name="assets")

    def current_user(session_token: str | None) -> dict | None:
        if not session_token:
            return None
        return sessions.resolve_session(storage, session_token)

    application.include_router(router_for(storage, current_user, SESSION_COOKIE_NAME))

    def require_teacher_access(teacher_code: str | None, session_token: str | None) -> None:
        account = current_user(session_token)
        if account is not None:
            if account["role"] != "teacher":
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостаточно прав")
            return

        # The shared demo code remains only as a migration fallback. A valid
        # student session cannot fall back to this legacy credential.
        if not legacy_teacher_key_enabled:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход преподавателя")
        if not secret:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Код преподавателя не настроен")
        if teacher_code is None or not secrets.compare_digest(teacher_code, secret):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход преподавателя")

    def require_assignment_management(assignment_id: int, teacher_code: str | None, session_token: str | None) -> None:
        require_teacher_access(teacher_code, session_token)
        if not assignment_audiences.can_manage(storage, assignment_id, current_user(session_token)):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")

    @application.get("/", include_in_schema=False)
    def homepage():
        return FileResponse(PUBLIC_DIR / "index.html")

    @application.get("/health")
    def health():
        return {"status": "ok"}

    @application.get("/api/config")
    def public_config(response: Response):
        """Expose only public feature flags; never expose server secrets."""
        response.headers["Cache-Control"] = "no-store"
        return {"student_registration_enabled": registration_enabled,
                "anonymous_submissions_enabled": anonymous_submissions_enabled,
                "legacy_teacher_key_enabled": legacy_teacher_key_enabled,
                "student_invitation_required": invitation_required}

    @application.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
    def register_student(payload: AccountRegistration, response: Response):
        if not registration_enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Самостоятельная регистрация отключена")
        try:
            if invitation_required or payload.invitation is not None:
                if not payload.invitation:
                    raise HTTPException(status.HTTP_403_FORBIDDEN, "Требуется приглашение")
                account = invitations.register(storage, payload.invitation, payload.username, hash_password(payload.password))
                if account is None:
                    raise HTTPException(status.HTTP_403_FORBIDDEN, "Приглашение недействительно")
            else:
                account = db.create_user(storage, payload.username, hash_password(payload.password), "student")
        except sqlite3.IntegrityError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Имя пользователя уже занято") from None
        response.headers["Cache-Control"] = "no-store"
        return account

    @application.post("/api/auth/login")
    def login(payload: AccountLogin, response: Response):
        wait = login_limits.retry_after(storage, payload.username)
        if wait:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Слишком много попыток входа. Повторите позже",
                headers={"Retry-After": str(wait)},
            )
        credentials = db.get_user_credentials(storage, payload.username)
        encoded_hash = credentials["password_hash"] if credentials is not None else None
        if not verify_login_password(payload.password, encoded_hash):
            login_limits.record_failure(storage, payload.username)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверное имя пользователя или пароль")

        login_limits.clear_failures(storage, payload.username)
        token = sessions.issue_authenticated_session(storage, credentials["id"], encoded_hash)
        if token is None:
            raise HTTPException(401, "Учётные данные изменились. Войдите снова")
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=sessions.SESSION_SECONDS,
            path="/",
            secure=secure_cookie,
            httponly=True,
            samesite="strict",
        )
        response.headers["Cache-Control"] = "no-store"
        return {
            "id": credentials["id"],
            "username": credentials["username"],
            "role": credentials["role"],
        }

    @application.get("/api/auth/me")
    def auth_me(
        response: Response,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        account = current_user(session_token)
        if account is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход")
        response.headers["Cache-Control"] = "no-store"
        return account

    @application.get("/api/auth/profile")
    def auth_profile(
        response: Response,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        account = current_user(session_token)
        if account is None:
            raise HTTPException(401, "Требуется вход")
        response.headers["Cache-Control"] = "no-store"
        return account_settings.profile(storage, account["id"])

    @application.post("/api/auth/password", status_code=204)
    def change_password(
        payload: PasswordChange,
        response: Response,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        account = current_user(session_token)
        if account is None:
            raise HTTPException(401, "Требуется вход")
        current = payload.current_password.get_secret_value()
        replacement = payload.new_password.get_secret_value()
        if not 1 <= len(current) <= 1024 or not 8 <= len(replacement) <= 1024:
            raise HTTPException(400, "Новый пароль должен содержать от 8 до 1024 символов")
        if current == replacement:
            raise HTTPException(400, "Новый пароль должен отличаться от текущего")
        wait = login_limits.retry_after(storage, account["username"])
        if wait:
            raise HTTPException(429, "Слишком много попыток. Повторите позже",
                                headers={"Retry-After": str(wait)})
        result = account_settings.change_password(storage, account["id"], session_token,
                                                  current, replacement)
        if result == "incorrect":
            login_limits.record_failure(storage, account["username"])
            raise HTTPException(403, "Текущий пароль неверен")
        if result != "changed":
            raise HTTPException(401, "Сессия истекла. Войдите снова")
        login_limits.clear_failures(storage, account["username"])
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", secure=secure_cookie,
                               httponly=True, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        response.status_code = 204
        return response

    @application.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(
        response: Response,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        if session_token:
            sessions.end_session(storage, session_token)
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            secure=secure_cookie,
            httponly=True,
            samesite="strict",
        )
        response.headers["Cache-Control"] = "no-store"
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    @application.get("/api/assignments")
    def assignments(
        response: Response,
        q: str = Query(default="", max_length=120),
        subject: str = Query(default="", max_length=60),
        include_archived: bool = False,
        limit: int | None = Query(default=None, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        sort: Literal["newest", "oldest", "title"] = "newest",
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        if include_archived:
            require_teacher_access(x_teacher_key, session_token)
        response.headers["Cache-Control"] = "no-store"
        visible = assignment_audiences.visible_ids(storage, current_user(session_token))
        return db.list_assignments(storage, query=q, subject=subject, include_archived=include_archived,
                                   limit=limit, offset=offset, sort=sort, visible_ids=visible)

    @application.patch("/api/assignments/{assignment_id}/archive")
    def archive_assignment(
        assignment_id: int,
        payload: ArchiveUpdate,
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        require_assignment_management(assignment_id, x_teacher_key, session_token)
        assignment = db.set_assignment_archived(storage, assignment_id, payload.archived)
        if assignment is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")
        return assignment

    @application.post("/api/assignments", status_code=status.HTTP_201_CREATED)
    def create_assignment(
        payload: AssignmentCreate,
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        require_teacher_access(x_teacher_key, session_token)
        due_at = payload.due_at.isoformat().replace("+00:00", "Z") if payload.due_at else None
        if payload.group_ids:
            account = current_user(session_token)
            if account is None:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Для назначения группам требуется персональный вход")
            assignment = assignment_audiences.create(storage, account["id"], payload.group_ids,
                                                      payload.title, payload.subject, payload.description, due_at)
            if assignment is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Группа не найдена")
            return assignment
        return db.add_assignment(storage, payload.title, payload.subject, payload.description, due_at)

    @application.post("/api/assignments/{assignment_id}/submissions", status_code=status.HTTP_201_CREATED)
    def create_submission(
        assignment_id: int,
        payload: SubmissionCreate,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        account = current_user(session_token)
        if account is None and not anonymous_submissions_enabled:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Для отправки решения требуется вход ученика")
        if account is not None and account["role"] != "student":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Отправлять решения могут только ученики")
        submission = assignment_audiences.submit(storage, assignment_id, account, payload.student_name, payload.answer)
        if submission is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено или находится в архиве")
        return submission

    @application.get("/api/me/submissions")
    def my_submissions(
        response: Response,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        account = current_user(session_token)
        if account is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход")
        if account["role"] != "student":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Доступно только ученику")
        response.headers["Cache-Control"] = "no-store"
        return db.list_user_submissions(storage, account["id"])

    @application.get("/api/assignments/{assignment_id}/submissions")
    def submissions(
        response: Response,
        assignment_id: int,
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        require_assignment_management(assignment_id, x_teacher_key, session_token)
        response.headers["Cache-Control"] = "no-store"
        return db.list_submissions(storage, assignment_id)

    @application.patch("/api/assignments/{assignment_id}/submissions/{submission_id}/review")
    def update_submission_review(
        assignment_id: int,
        submission_id: int,
        payload: SubmissionReview,
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        require_assignment_management(assignment_id, x_teacher_key, session_token)
        if payload.review_status == "revision" and not payload.teacher_comment:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Укажите комментарий для доработки")
        reviewed = db.review_submission(storage, assignment_id, submission_id,
                                        payload.review_status, payload.teacher_comment)
        if reviewed is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Ответ не найден")
        return reviewed

    @application.get("/api/assignments/{assignment_id}/submissions.csv")
    def export_submissions(
        assignment_id: int,
        x_teacher_key: str | None = Header(default=None),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    ):
        require_assignment_management(assignment_id, x_teacher_key, session_token)
        content = submissions_csv(db.list_submissions(storage, assignment_id))
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="submissions-{assignment_id}.csv"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    return application


app = create_app()
