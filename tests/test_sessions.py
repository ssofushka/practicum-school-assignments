"""Session persistence and expiry tests using only synthetic accounts."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from practicum import db, sessions
from practicum.passwords import hash_password


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "sessions.db"
        db.initialize_database(self.path)
        self.teacher = db.create_user(self.path, "demo_teacher", hash_password("test-passphrase"), "teacher")
        self.student = db.create_user(self.path, "demo_student", hash_password("other-passphrase"), "student")

    def tearDown(self):
        self.temp.cleanup()

    def test_token_is_random_and_database_stores_digest_only(self):
        first = sessions.issue_session(self.path, self.teacher["id"], now=100)
        second = sessions.issue_session(self.path, self.teacher["id"], now=100)
        self.assertNotEqual(first, second)
        self.assertEqual(len(first), 43)
        with sqlite3.connect(self.path) as conn:
            hashes = [row[0] for row in conn.execute("SELECT token_hash FROM sessions")]
        self.assertEqual(len(hashes), 2)
        self.assertNotIn(first, hashes)
        self.assertIn(sessions.token_digest(first), hashes)

    def test_expiry_and_unknown_tokens(self):
        token = sessions.issue_session(self.path, self.student["id"], now=100)
        self.assertEqual(sessions.resolve_session(self.path, token, now=100)["role"], "student")
        self.assertIsNone(sessions.resolve_session(self.path, token, now=100 + sessions.SESSION_SECONDS))
        self.assertIsNone(sessions.resolve_session(self.path, "bad", now=100))
        self.assertIsNone(sessions.resolve_session(self.path, "x" * 43, now=100))
        self.assertIsNone(sessions.resolve_session(self.path, "Ж" * 43, now=100))

    def test_revoke_only_one_session(self):
        first = sessions.issue_session(self.path, self.teacher["id"], now=100)
        second = sessions.issue_session(self.path, self.teacher["id"], now=100)
        self.assertTrue(sessions.end_session(self.path, first))
        self.assertFalse(sessions.end_session(self.path, first))
        self.assertFalse(sessions.end_session(self.path, "invalid"))
        self.assertIsNone(sessions.resolve_session(self.path, first, now=101))
        self.assertIsNotNone(sessions.resolve_session(self.path, second, now=101))

    def test_cleanup_and_idempotent_migration(self):
        expired = sessions.issue_session(self.path, self.student["id"], now=100)
        active = sessions.issue_session(self.path, self.teacher["id"], now=200)
        cutoff = 100 + sessions.SESSION_SECONDS
        db.initialize_database(self.path)
        self.assertEqual(db.prune_expired_sessions(self.path, cutoff), 1)
        self.assertIsNone(sessions.resolve_session(self.path, expired, now=cutoff))
        self.assertEqual(sessions.resolve_session(self.path, active, now=cutoff)["id"], self.teacher["id"])
        self.assertEqual(db.prune_expired_sessions(self.path, cutoff), 0)

    def test_invalid_user_cannot_create_session(self):
        with self.assertRaises(sqlite3.IntegrityError):
            sessions.issue_session(self.path, 999999, now=100)
