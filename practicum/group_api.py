"""Session-only group API; the legacy shared key cannot grant ownership."""
import sqlite3
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from practicum import groups, invitations, progress
from practicum.export import group_progress_csv
from practicum.progress_models import GroupProgress


class GroupCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class MemberCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        return value.strip().casefold() if isinstance(value, str) else value


def router_for(database: Path, resolve_user: Callable, cookie_name: str) -> APIRouter:
    router = APIRouter(prefix="/api/groups", tags=["groups"])

    def account(response: Response, token: str | None = Cookie(default=None, alias=cookie_name)) -> dict:
        user = resolve_user(token)
        if user is None:
            raise HTTPException(401, "Требуется вход")
        response.headers["Cache-Control"] = "no-store"
        return user

    def teacher(user: dict = Depends(account)) -> dict:
        if user["role"] != "teacher":
            raise HTTPException(403, "Недостаточно прав")
        return user

    @router.get("")
    def list_groups(user: dict = Depends(account)):
        if user["role"] == "teacher":
            return groups.teacher_groups(database, user["id"])
        return groups.student_groups(database, user["id"])

    @router.post("", status_code=201)
    def create(payload: GroupCreate, user: dict = Depends(teacher)):
        try:
            return groups.create_group(database, user["id"], payload.name)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Группа с таким названием уже существует") from None

    @router.post("/{group_id}/invitations", status_code=201)
    def issue_invitation(group_id: int, user: dict = Depends(teacher)):
        try:
            token = invitations.issue(database, group_id=group_id, teacher_id=user["id"])
        except LookupError:
            raise HTTPException(404, "Группа не найдена") from None
        return {"invitation": token, "expires_in": 86400}

    def report_for(group_id: int, user: dict) -> dict:
        result = progress.group_report(database, user["id"], group_id)
        if result is None:
            raise HTTPException(404, "Группа не найдена")
        return result

    @router.get("/{group_id}/progress", response_model=GroupProgress)
    def group_progress(group_id: int, user: dict = Depends(teacher)):
        return report_for(group_id, user)

    @router.get("/{group_id}/progress.csv")
    def export_progress(group_id: int, user: dict = Depends(teacher)):
        return Response(
            content=group_progress_csv(report_for(group_id, user)),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="group-{group_id}-progress.csv"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/{group_id}/members")
    def list_members(group_id: int, user: dict = Depends(teacher)):
        result = groups.members(database, user["id"], group_id)
        if result is None:
            raise HTTPException(404, "Группа не найдена")
        return result

    @router.post("/{group_id}/members")
    def add(group_id: int, payload: MemberCreate, user: dict = Depends(teacher)):
        result = groups.add_member(database, user["id"], group_id, payload.username)
        if result is None:
            raise HTTPException(404, "Группа или ученик не найдены")
        return result

    @router.delete("/{group_id}/members/{student_id}", status_code=204)
    def remove(group_id: int, student_id: int, user: dict = Depends(teacher)):
        if not groups.remove_member(database, user["id"], group_id, student_id):
            raise HTTPException(404, "Группа не найдена")
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
