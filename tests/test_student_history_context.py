"""Regression tests for the private student's assignment context."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum.app import create_app


class StudentHistoryContextTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(
            database_path=Path(self.directory.name) / "history.db",
            teacher_key="local-demo-key",
            session_cookie_secure=False,
        ))
        self.client.__enter__()
        self.headers = {"X-Teacher-Key": "local-demo-key"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def test_history_includes_assignment_context_even_after_archiving(self):
        assignment = self.client.post("/api/assignments", headers=self.headers, json={
            "title": "Алгоритмы", "subject": "Информатика",
            "description": "Решите задачу с использованием цикла.",
        })
        self.assertEqual(assignment.status_code, 201)
        assignment_id = assignment.json()["id"]
        registered = self.client.post("/api/auth/register", json={
            "username": "demo_student", "password": "test-password-123",
        })
        self.assertEqual(registered.status_code, 201)
        login = self.client.post("/api/auth/login", json={
            "username": "demo_student", "password": "test-password-123",
        })
        self.assertEqual(login.status_code, 200)
        submitted = self.client.post(f"/api/assignments/{assignment_id}/submissions", json={
            "student_name": "demo_student", "answer": "for i in range(10): print(i)",
        })
        self.assertEqual(submitted.status_code, 201)
        history = self.client.get("/api/me/submissions")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()), 1)
        item = history.json()[0]
        self.assertEqual(item["assignment_title"], "Алгоритмы")
        self.assertEqual(item["assignment_subject"], "Информатика")
        self.assertEqual(item["assignment_archived"], 0)
        self.assertEqual(item["id"], submitted.json()["id"])

        # Teacher cannot use the legacy key through an active student session.
        self.assertEqual(self.client.patch(
            f"/api/assignments/{assignment_id}/archive", headers=self.headers,
            json={"archived": True},
        ).status_code, 403)
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.patch(
            f"/api/assignments/{assignment_id}/archive", headers=self.headers,
            json={"archived": True},
        ).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "username": "demo_student", "password": "test-password-123",
        }).status_code, 200)
        archived_history = self.client.get("/api/me/submissions").json()
        self.assertEqual(archived_history[0]["assignment_archived"], 1)
        self.assertEqual(archived_history[0]["assignment_title"], "Алгоритмы")

    def test_history_requires_student_session(self):
        response = self.client.get("/api/me/submissions")
        self.assertEqual(response.status_code, 401)
