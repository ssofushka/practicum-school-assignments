"""FastAPI application and its small JSON API."""

import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from practicum import db
from practicum.export import submissions_csv


BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "frontend"


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    subject: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=10, max_length=5000)
    due_at: datetime | None = None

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


def create_app(database_path: Path | None = None, teacher_key: str | None = None) -> FastAPI:
    storage = Path(database_path or os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "practicum.db")))
    secret = teacher_key if teacher_key is not None else os.getenv("TEACHER_KEY", "")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        db.initialize_database(storage)
        yield

    application = FastAPI(title="Практикум", version="0.1.0", lifespan=lifespan)
    application.mount("/assets", StaticFiles(directory=str(PUBLIC_DIR)), name="assets")

    def require_teacher_key(value: str | None) -> None:
        # Without an explicitly configured key the teacher API stays disabled.
        if not secret:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Код преподавателя не настроен")
        if value is None or not secrets.compare_digest(value, secret):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный код преподавателя")

    @application.get("/", include_in_schema=False)
    def homepage():
        return FileResponse(PUBLIC_DIR / "index.html")

    @application.get("/health")
    def health():
        return {"status": "ok"}

    @application.get("/api/assignments")
    def assignments(
        q: str = Query(default="", max_length=120),
        subject: str = Query(default="", max_length=60),
        include_archived: bool = False,
        limit: int | None = Query(default=None, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        sort: Literal["newest", "oldest", "title"] = "newest",
        x_teacher_key: str | None = Header(default=None),
    ):
        if include_archived:
            require_teacher_key(x_teacher_key)
        return db.list_assignments(storage, query=q, subject=subject, include_archived=include_archived,
                                   limit=limit, offset=offset, sort=sort)

    @application.patch("/api/assignments/{assignment_id}/archive")
    def archive_assignment(assignment_id: int, payload: ArchiveUpdate, x_teacher_key: str | None = Header(default=None)):
        require_teacher_key(x_teacher_key)
        assignment = db.set_assignment_archived(storage, assignment_id, payload.archived)
        if assignment is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")
        return assignment

    @application.post("/api/assignments", status_code=status.HTTP_201_CREATED)
    def create_assignment(payload: AssignmentCreate, x_teacher_key: str | None = Header(default=None)):
        require_teacher_key(x_teacher_key)
        return db.add_assignment(storage, payload.title, payload.subject, payload.description,
                                 payload.due_at.isoformat().replace("+00:00", "Z") if payload.due_at else None)

    @application.post("/api/assignments/{assignment_id}/submissions", status_code=status.HTTP_201_CREATED)
    def create_submission(assignment_id: int, payload: SubmissionCreate):
        if not db.assignment_exists(storage, assignment_id, include_archived=False):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено или находится в архиве")
        return db.add_submission(storage, assignment_id, payload.student_name, payload.answer)

    @application.get("/api/assignments/{assignment_id}/submissions")
    def submissions(assignment_id: int, x_teacher_key: str | None = Header(default=None)):
        require_teacher_key(x_teacher_key)
        if not db.assignment_exists(storage, assignment_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")
        return db.list_submissions(storage, assignment_id)

    @application.patch("/api/assignments/{assignment_id}/submissions/{submission_id}/review")
    def update_submission_review(assignment_id: int, submission_id: int, payload: SubmissionReview,
                                 x_teacher_key: str | None = Header(default=None)):
        require_teacher_key(x_teacher_key)
        if payload.review_status == "revision" and not payload.teacher_comment:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Укажите комментарий для доработки")
        reviewed = db.review_submission(storage, assignment_id, submission_id,
                                        payload.review_status, payload.teacher_comment)
        if reviewed is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Ответ не найден")
        return reviewed

    @application.get("/api/assignments/{assignment_id}/submissions.csv")
    def export_submissions(assignment_id: int, x_teacher_key: str | None = Header(default=None)):
        require_teacher_key(x_teacher_key)
        if not db.assignment_exists(storage, assignment_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Задание не найдено")
        content = submissions_csv(db.list_submissions(storage, assignment_id))
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="submissions-{assignment_id}.csv"', "X-Content-Type-Options": "nosniff"},
        )

    return application


app = create_app()
