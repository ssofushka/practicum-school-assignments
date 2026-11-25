import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from practicum import invitations
from practicum.app import create_app


class InvitationTests(unittest.TestCase):
    def test_single_use_and_duplicate_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.db"
            with TestClient(create_app(database_path=database, invitation_required=True)) as client:
                def register(name, token=None):
                    return client.post("/api/auth/register", json={
                        "username": name, "password": "synthetic-password", "invitation": token
                    })
                self.assertEqual(register("demo_one").status_code, 403)
                first = invitations.issue(database)
                self.assertEqual(register("demo_one", first).status_code, 201)
                self.assertEqual(register("demo_two", first).status_code, 403)
                second = invitations.issue(database)
                self.assertEqual(register("demo_one", second).status_code, 409)
                self.assertEqual(register("demo_two", second).status_code, 201)

    def test_expired_invitation(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.db"
            with TestClient(create_app(database_path=database, invitation_required=True)) as client:
                with patch("practicum.invitations.time.time", return_value=100):
                    token = invitations.issue(database, lifetime=1)
                with patch("practicum.invitations.time.time", return_value=101):
                    response = client.post("/api/auth/register", json={
                        "username": "demo_student", "password": "synthetic-password", "invitation": token
                    })
                self.assertEqual(response.status_code, 403)
