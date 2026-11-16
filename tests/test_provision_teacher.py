"""Teacher provisioning tests use only temporary databases and fake credentials."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from practicum import db
from practicum.provision_teacher import create_teacher_account


class TeacherProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "teacher.db"

    def tearDown(self):
        self.temp.cleanup()

    def test_provisioned_teacher_can_be_looked_up_without_exposing_hash(self):
        account = create_teacher_account(self.path, "Demo_Teacher", "synthetic-teacher-password")
        self.assertEqual(account["username"], "demo_teacher")
        self.assertEqual(account["role"], "teacher")
        self.assertNotIn("password_hash", account)
        credentials = db.get_user_credentials(self.path, "DEMO_TEACHER")
        self.assertIsNotNone(credentials)
        self.assertNotEqual(credentials["password_hash"], "synthetic-teacher-password")

    def test_duplicate_teacher_login_is_rejected(self):
        create_teacher_account(self.path, "demo_teacher", "synthetic-teacher-password")
        with self.assertRaises(sqlite3.IntegrityError):
            create_teacher_account(self.path, "DEMO_TEACHER", "another-synthetic-password")

    def test_weak_password_is_rejected_before_account_creation(self):
        with self.assertRaises(ValueError):
            create_teacher_account(self.path, "demo_teacher", "short")
        self.assertIsNone(db.get_user_credentials(self.path, "demo_teacher"))
