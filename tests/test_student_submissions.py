"""Account-owned submissions and migration regression tests."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db
from practicum.app import create_app


class StudentSubmissionOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "test.db"
        self.client = TestClient(create_app(
            database_path=self.path, teacher_key="test-teacher-code",
            session_cookie_secure=False,
        ))
        self.client.__enter__()
        result = self.client.post(
            "/api/assignments", headers={"X-Teacher-Key": "test-teacher-code"},
            json={"title": "Циклы Python", "subject": "Информатика",
                  "description": "Напишите решение для тестового задания."},
        )
        self.assertEqual(result.status_code, 201)
        self.assignment_id = result.json()["id"]

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def login(self, username):
        self.client.cookies.clear()
        response = self.client.post("/api/auth/register", json={
            "username": username, "password": "synthetic-password-123",
        })
        self.assertEqual(response.status_code, 201, response.text)
        response = self.client.post("/api/auth/login", json={
            "username": username, "password": "synthetic-password-123",
        })
        self.assertEqual(response.status_code, 200, response.text)

    def submit(self, name="Another student"):
        return self.client.post(
            f"/api/assignments/{self.assignment_id}/submissions",
            json={"student_name": name, "answer": "for i in range(10): print(i)"},
        )

    def test_student_sees_only_owned_submissions_and_feedback(self):
        self.assertEqual(self.client.get("/api/me/submissions").status_code, 401)
        anonymous = self.submit("Anonymous demo")
        self.assertEqual(anonymous.status_code, 201)
        self.assertIsNone(anonymous.json()["user_id"])

        self.login("alice")
        first = self.submit("spoofed-name")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json()["student_name"], "alice")
        alice_id = first.json()["user_id"]
        self.assertIsNotNone(alice_id)
        self.assertEqual([r["id"] for r in self.client.get("/api/me/submissions").json()],
                         [first.json()["id"]])

        review = self.client.patch(
            f"/api/assignments/{self.assignment_id}/submissions/{first.json()['id']}/review",
            headers={"X-Teacher-Key": "test-teacher-code"},
            json={"review_status": "accepted", "teacher_comment": "Well done"},
        )
        # A valid student session cannot use the legacy teacher key.
        self.assertEqual(review.status_code, 403)
        self.client.cookies.clear()
        review = self.client.patch(
            f"/api/assignments/{self.assignment_id}/submissions/{first.json()['id']}/review",
            headers={"X-Teacher-Key": "test-teacher-code"},
            json={"review_status": "accepted", "teacher_comment": "Well done"},
        )
        self.assertEqual(review.status_code, 200)

        self.login("bob")
        second = self.submit()
        self.assertNotEqual(second.json()["user_id"], alice_id)
        self.assertEqual([r["id"] for r in self.client.get("/api/me/submissions").json()],
                         [second.json()["id"]])
        self.assertNotIn("Well done", str(self.client.get("/api/me/submissions").json()))
        self.client.cookies.clear()
        response = self.client.post("/api/auth/login", json={
            "username": "alice", "password": "synthetic-password-123",
        })
        self.assertEqual(response.status_code, 200)
        mine = self.client.get("/api/me/submissions")
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine.headers["cache-control"], "no-store")
        self.assertEqual(mine.json()[0]["teacher_comment"], "Well done")
        self.assertEqual(mine.json()[0]["review_status"], "accepted")

    def test_old_submission_schema_migrates_without_claiming_anonymous_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.db"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE assignments (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
                             "subject TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL)")
                conn.execute("CREATE TABLE submissions (id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, "
                             "student_name TEXT NOT NULL, answer TEXT NOT NULL, submitted_at TEXT NOT NULL)")
                conn.execute("INSERT INTO assignments VALUES (1, 'Old', 'IT', 'Description', '2026-01-01')")
                conn.execute("INSERT INTO submissions VALUES (1, 1, 'Demo', 'Saved answer', '2026-01-01')")
            db.initialize_database(path)
            db.initialize_database(path)
            row = db.list_submissions(path, 1)[0]
            self.assertEqual(row["answer"], "Saved answer")
            self.assertIsNone(row["user_id"])
            self.assertEqual(db.list_user_submissions(path, 999), [])


if __name__ == "__main__":
    unittest.main()
