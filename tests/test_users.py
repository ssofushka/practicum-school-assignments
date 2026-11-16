"""Tests for the additive account schema, without real student data."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from practicum import db
from practicum.passwords import hash_password, verify_password


class UserStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "accounts.db"
        db.initialize_database(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_and_lookup_without_exposing_hash_in_public_result(self):
        hashed = hash_password("test-only-password")
        user = db.create_user(self.path, "demo_teacher", hashed, "teacher")
        self.assertEqual(user["role"], "teacher")
        self.assertNotIn("password_hash", user)
        credentials = db.get_user_credentials(self.path, "demo_teacher")
        self.assertEqual(credentials["id"], user["id"])
        self.assertTrue(verify_password("test-only-password", credentials["password_hash"]))

    def test_duplicate_username_case_insensitive(self):
        db.create_user(self.path, "Example", hash_password("test-password-one"), "student")
        with self.assertRaises(sqlite3.IntegrityError):
            db.create_user(self.path, "example", hash_password("test-password-two"), "student")
        self.assertIsNotNone(db.get_user_credentials(self.path, "EXAMPLE"))

    def test_roles_and_input_validation(self):
        for role in ("admin", "", "Teacher"):
            with self.assertRaises(ValueError):
                db.create_user(self.path, "example", hash_password("test-password"), role)
        for invalid_username in ("a", "student name", "   "):
            with self.subTest(username=invalid_username):
                with self.assertRaises(ValueError):
                    db.create_user(self.path, invalid_username, hash_password("test-password"), "student")
        with self.assertRaises(ValueError):
            db.create_user(self.path, "student1", "plain-password", "student")
        self.assertIsNone(db.get_user_credentials(self.path, "missing"))

    def test_schema_migration_preserves_assignments(self):
        with db.connection(self.path) as connection:
            connection.execute(
                "INSERT INTO assignments(title,subject,description) VALUES (?,?,?)",
                ("Задание", "IT", "Тестовое описание"),
            )
        db.initialize_database(self.path)
        db.initialize_database(self.path)
        self.assertEqual(len(db.list_assignments(self.path)), 1)
        db.create_user(self.path, "demo_student", hash_password("test-password"), "student")
        self.assertEqual(len(db.list_assignments(self.path)), 1)
