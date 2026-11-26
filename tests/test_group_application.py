"""Exercise groups through the real application and its persisted sessions."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db
from practicum.app import create_app
from practicum.passwords import hash_password


class GroupApplicationTests(unittest.TestCase):
    def test_session_access_and_membership_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.db"
            password = "synthetic-password-123"

            def app():
                return create_app(database_path=database, teacher_key="synthetic-key",
                                  session_cookie_secure=False, registration_enabled=True,
                                  invitation_required=False)

            def login(client, username):
                response = client.post("/api/auth/login", json={"username": username, "password": password})
                self.assertEqual(response.status_code, 200, response.text)

            with TestClient(app()) as client:
                db.create_user(database, "demo_teacher", hash_password(password), "teacher")
                self.assertEqual(client.post("/api/auth/register", json={
                    "username": "demo_student", "password": password,
                }).status_code, 201)
                self.assertEqual(client.post("/api/groups", headers={"X-Teacher-Key": "synthetic-key"},
                                             json={"name": "Демо 8А"}).status_code, 401)
                login(client, "demo_teacher")
                created = client.post("/api/groups", json={"name": "Демо 8А"})
                self.assertEqual(created.status_code, 201, created.text)
                group_id = created.json()["id"]
                url = f"/api/groups/{group_id}/members"
                self.assertEqual(client.post(url, json={"username": "demo_student"}).status_code, 200)
                self.assertEqual(client.post("/api/auth/logout").status_code, 204)
                self.assertEqual(client.get("/api/groups").status_code, 401)

            with TestClient(app()) as client:
                login(client, "demo_student")
                self.assertEqual([g["id"] for g in client.get("/api/groups").json()], [group_id])
                self.assertEqual(client.get(url).status_code, 403)
                self.assertEqual(client.post("/api/auth/logout").status_code, 204)
                login(client, "demo_teacher")
                self.assertEqual(client.get(url).json()[0]["username"], "demo_student")
