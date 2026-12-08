"""Profile and password-change regression tests using synthetic accounts."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db, sessions
from practicum.app import create_app
from practicum.passwords import hash_password


class AccountSettingsTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(directory) / "settings.db"
        self.app = create_app(database_path=self.database, session_cookie_secure=False,
                              legacy_teacher_key_enabled=False)
        self.client = self.enterContext(TestClient(self.app))
        self.old = "synthetic-old-password"
        self.new = "synthetic-new-password"
        self.teacher = db.create_user(self.database, "demo_teacher", hash_password(self.old), "teacher")
        self.student = db.create_user(self.database, "demo_student", hash_password(self.old), "student")

    def login(self, client, username, password):
        return client.post("/api/auth/login", json={"username": username, "password": password})

    def change(self, current, new):
        return self.client.post("/api/auth/password", json={"current_password": current, "new_password": new})

    def test_profile_only_contains_own_public_account_fields(self):
        self.assertEqual(self.client.get("/api/auth/profile").status_code, 401)
        self.assertEqual(self.change(self.old, self.new).status_code, 401)
        for account in (self.teacher, self.student):
            self.assertEqual(self.login(self.client, account["username"], self.old).status_code, 200)
            result = self.client.get("/api/auth/profile")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), account)
            self.assertEqual(result.headers["cache-control"], "no-store")

    def test_password_change_revokes_all_own_sessions_and_preserves_other_users(self):
        second = TestClient(self.app)
        other = TestClient(self.app)
        self.addCleanup(second.close)
        self.addCleanup(other.close)
        self.assertEqual(self.login(self.client, "demo_teacher", self.old).status_code, 200)
        self.assertEqual(self.login(second, "demo_teacher", self.old).status_code, 200)
        self.assertEqual(self.login(other, "demo_student", self.old).status_code, 200)
        old_hash = db.get_user_credentials(self.database, "demo_teacher")["password_hash"]
        result = self.change(self.old, self.new)
        self.assertEqual(result.status_code, 204, result.text)
        self.assertEqual(result.content, b"")
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(second.get("/api/auth/me").status_code, 401)
        self.assertEqual(other.get("/api/auth/me").status_code, 200)
        self.assertIsNone(sessions.issue_authenticated_session(self.database, self.teacher["id"], old_hash))
        self.assertEqual(self.login(self.client, "demo_teacher", self.old).status_code, 401)
        self.assertEqual(self.login(self.client, "demo_teacher", self.new).status_code, 200)

    def test_invalid_password_and_throttling(self):
        self.assertEqual(self.login(self.client, "demo_student", self.old).status_code, 200)
        self.assertEqual(self.change(self.old, "short").status_code, 400)
        self.assertEqual(self.change(self.old, self.old).status_code, 400)
        for _ in range(5):
            self.assertEqual(self.change("wrong-password", self.new).status_code, 403)
        result = self.change(self.old, self.new)
        self.assertEqual(result.status_code, 429)
        self.assertIn("retry-after", result.headers)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_student_can_change_own_password(self):
        self.assertEqual(self.login(self.client, "demo_student", self.old).status_code, 200)
        self.assertEqual(self.change(self.old, self.new).status_code, 204)
        self.assertEqual(self.login(self.client, "demo_student", self.new).status_code, 200)
        self.assertEqual(self.login(self.client, "demo_teacher", self.old).status_code, 200)
