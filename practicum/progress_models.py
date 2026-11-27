"""Typed public response for the group progress endpoint."""
from datetime import datetime

from pydantic import BaseModel, Field


class ProgressCounts(BaseModel):
    total: int = Field(ge=0)
    accepted: int = Field(ge=0)
    pending: int = Field(ge=0)
    revision: int = Field(ge=0)
    missing: int = Field(ge=0)
    overdue_missing: int = Field(ge=0)


class StudentProgress(ProgressCounts):
    id: int
    username: str


class AssignmentProgress(ProgressCounts):
    id: int
    title: str
    subject: str
    due_at: str | None


class ReportGroup(BaseModel):
    id: int
    name: str


class GroupProgress(BaseModel):
    group: ReportGroup
    generated_at: datetime
    student_count: int = Field(ge=0)
    assignment_count: int = Field(ge=0)
    summary: ProgressCounts
    students: list[StudentProgress]
    assignments: list[AssignmentProgress]
