import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db
from practicum.app import create_app
from practicum.passwords import hash_password


class LegacyTeacherKeyTests(unittest.TestCase):
    def test_disabled_key_requires_teacher_session(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            app = create_app(database_path=path, teacher_key="demo-key",
                             session_cookie_secure=False,
                             legacy_teacher_key_enabled=False)
            with TestClient(app) as client:
                headers = {"X-Teacher-Key": "demo-key"}
                url = "/api/assignments?include_archived=true"
                self.assertEqual(client.get(url, headers=headers).status_code, 401)
                db.create_user(path, "demo_teacher", hash_password("synthetic-password"), "teacher")
                self.assertEqual(client.post("/api/auth/login", json={
                    "username": "demo_teacher", "password": "synthetic-password"
                }).status_code, 200)
                self.assertEqual(client.get(url).status_code, 200)

    def test_enabled_key_preserves_demo_access(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(database_path=Path(directory) / "test.db",
                             teacher_key="demo-key", legacy_teacher_key_enabled=True)
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/assignments?include_archived=true",
                    headers={"X-Teacher-Key": "demo-key"}).status_code, 200)
