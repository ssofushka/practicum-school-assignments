"""HTTP authentication tests with synthetic users and isolated SQLite files."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db
from practicum.app import create_app
from practicum.passwords import hash_password, verify_login_password
from practicum.provision_teacher import create_teacher_account


class AuthenticationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "auth.db"
        self.client = TestClient(
            create_app(database_path=self.database, teacher_key="legacy-demo-key", session_cookie_secure=False)
        )
        self.client.__enter__()
        self.teacher = create_teacher_account(
            self.database, "demo_teacher", "synthetic-teacher-password"
        )

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def register_student(self, username="demo_student"):
        return self.client.post(
            "/api/auth/register",
            json={"username": username, "password": "synthetic-student-password"},
        )

    def login(self, username, password):
        return self.client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )

    def test_student_registration_normalizes_username_and_never_returns_hash(self):
        response = self.register_student("  Demo_Student  ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["username"], "demo_student")
        self.assertEqual(response.json()["role"], "student")
        self.assertNotIn("password_hash", response.json())
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_registration_rejects_duplicate_casefolded_username(self):
        self.assertEqual(self.register_student("Example_Student").status_code, 201)
        duplicate = self.register_student("EXAMPLE_STUDENT")
        self.assertEqual(duplicate.status_code, 409)

    def test_registration_rejects_spaces_and_weak_passwords(self):
        for payload in (
            {"username": "student name", "password": "synthetic-student-password"},
            {"username": "student_2", "password": "short"},
            {"username": "   ", "password": "synthetic-student-password"},
        ):
            self.assertEqual(self.client.post("/api/auth/register", json=payload).status_code, 422)

    def test_login_sets_http_only_cookie_and_me_returns_role(self):
        self.register_student()
        response = self.login("DEMO_STUDENT", "synthetic-student-password")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], "student")
        self.assertNotIn("token", response.json())
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertIn("max-age=43200", cookie)
        self.assertIn("path=/", cookie)
        self.assertNotIn("secure", cookie)

        current = self.client.get("/api/auth/me")
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.json()["username"], "demo_student")
        self.assertEqual(current.json()["role"], "student")
        self.assertEqual(current.headers["cache-control"], "no-store")

    def test_login_failure_does_not_reveal_unknown_username(self):
        self.register_student()
        wrong_password = self.login("demo_student", "incorrect-password")
        unknown_user = self.login("missing_user", "incorrect-password")
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.json(), unknown_user.json())

    def test_logout_revokes_server_session_and_clears_cookie(self):
        self.login("demo_teacher", "synthetic-teacher-password")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 204)
        self.assertIn("max-age=0", response.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_teacher_session_can_use_teacher_api_without_shared_key(self):
        self.login("demo_teacher", "synthetic-teacher-password")
        response = self.client.post(
            "/api/assignments",
            json={
                "title": "Тест авторизации",
                "subject": "Информатика",
                "description": "Проверка доступа по учётной записи преподавателя.",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)

    def test_student_session_cannot_use_teacher_api_even_with_legacy_key(self):
        self.register_student()
        self.login("demo_student", "synthetic-student-password")
        response = self.client.post(
            "/api/assignments",
            headers={"X-Teacher-Key": "legacy-demo-key"},
            json={
                "title": "Запрещённое задание",
                "subject": "Информатика",
                "description": "Ученик не должен публиковать задания.",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_legacy_teacher_key_remains_available_without_account_cookie(self):
        response = self.client.post(
            "/api/assignments",
            headers={"X-Teacher-Key": "legacy-demo-key"},
            json={
                "title": "Совместимость",
                "subject": "Информатика",
                "description": "Старый демонстрационный способ доступа.",
            },
        )
        self.assertEqual(response.status_code, 201)

    def test_secure_cookie_flag_can_be_enabled(self):
        secure_database = Path(self.temp.name) / "secure.db"
        secure_client = TestClient(
            create_app(database_path=secure_database, teacher_key=None, session_cookie_secure=True)
        )
        with secure_client:
            create_teacher_account(secure_database, "secure_teacher", "synthetic-secure-password")
            response = secure_client.post(
                "/api/auth/login",
                json={"username": "secure_teacher", "password": "synthetic-secure-password"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("secure", response.headers["set-cookie"].lower())

    def test_login_password_helper_performs_generic_missing_user_check(self):
        self.assertTrue(verify_login_password("synthetic-password", hash_password("synthetic-password")))
        self.assertFalse(verify_login_password("synthetic-password", None))
