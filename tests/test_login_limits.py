"""Regression tests for persistent login throttling and HTTP responses."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db, login_limits
from practicum.app import create_app
from practicum.passwords import hash_password


class LoginLimitsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "demo.db"
        db.initialize_database(self.database)

    def test_five_failures_lock_out_and_expire(self):
        for _ in range(5):
            login_limits.record_failure(self.database, "Demo", now=1000)
        self.assertEqual(login_limits.retry_after(self.database, "demo", now=1000), 900)
        self.assertEqual(login_limits.retry_after(self.database, "DEMO", now=1899), 1)
        self.assertEqual(login_limits.retry_after(self.database, "demo", now=1900), 0)
        login_limits.record_failure(self.database, "demo", now=1900)
        self.assertEqual(login_limits.retry_after(self.database, "demo", now=1900), 0)

    def test_success_clears_failures_without_affecting_other_users(self):
        for _ in range(5):
            login_limits.record_failure(self.database, "demo", now=1000)
            login_limits.record_failure(self.database, "other", now=1000)
        login_limits.clear_failures(self.database, "demo")
        self.assertEqual(login_limits.retry_after(self.database, "demo", now=1000), 0)
        self.assertEqual(login_limits.retry_after(self.database, "other", now=1000), 900)

    def test_no_plaintext_usernames_stored(self):
        login_limits.record_failure(self.database, "private_student", now=1000)
        with db.connection(self.database) as connection:
            key = connection.execute("SELECT subject_hash FROM login_attempts").fetchone()[0]
        self.assertEqual(len(key), 64)
        self.assertNotIn("private_student", key)

    def test_migration_is_repeatable(self):
        login_limits.record_failure(self.database, "demo", now=1000)
        db.initialize_database(self.database)
        self.assertEqual(login_limits.retry_after(self.database, "demo", now=1000), 0)

    def test_http_login_returns_retry_after_and_keeps_existing_session_flow(self):
        db.create_user(self.database, "demo", hash_password("correct-password"), "student")
        app = create_app(
            database_path=self.database,
            teacher_key="demo-teacher-key",
            session_cookie_secure=False,
        )
        with TestClient(app) as client:
            for _ in range(5):
                response = client.post(
                    "/api/auth/login", json={"username": "demo", "password": "wrong-password"}
                )
                self.assertEqual(response.status_code, 401)
            blocked = client.post(
                "/api/auth/login", json={"username": "demo", "password": "correct-password"}
            )
            self.assertEqual(blocked.status_code, 429)
            self.assertGreater(int(blocked.headers["Retry-After"]), 0)
            self.assertNotIn("practicum_session", blocked.cookies)

            # A different username is unaffected by the locked account.
            other = client.post(
                "/api/auth/login", json={"username": "someone_else", "password": "wrong-password"}
            )
            self.assertEqual(other.status_code, 401)

    def test_successful_login_clears_prior_failures(self):
        db.create_user(self.database, "demo", hash_password("correct-password"), "student")
        with TestClient(create_app(database_path=self.database, session_cookie_secure=False)) as client:
            for _ in range(4):
                self.assertEqual(client.post(
                    "/api/auth/login", json={"username": "demo", "password": "wrong-password"}
                ).status_code, 401)
            success = client.post(
                "/api/auth/login", json={"username": "demo", "password": "correct-password"}
            )
            self.assertEqual(success.status_code, 200)
            self.assertEqual(login_limits.retry_after(self.database, "demo"), 0)
            self.assertEqual(client.get("/api/auth/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
