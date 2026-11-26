import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from practicum import db, invitations
from practicum.app import create_app
from practicum.passwords import hash_password


class GroupInvitationTests(unittest.TestCase):
    def test_group_invitation_access_and_redemption(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.db"
            with TestClient(create_app(database_path=database, session_cookie_secure=False,
                                       invitation_required=True)) as client:
                password = "synthetic-password"
                for name in ("demo_teacher", "other_teacher"):
                    db.create_user(database, name, hash_password(password), "teacher")
                def login(name):
                    client.post("/api/auth/logout")
                    self.assertEqual(client.post("/api/auth/login", json={
                        "username": name, "password": password}).status_code, 200)
                login("demo_teacher")
                group = client.post("/api/groups", json={"name": "Demo 7A"}).json()
                path = f"/api/groups/{group['id']}/invitations"
                issued = client.post(path)
                self.assertEqual(issued.status_code, 201)
                self.assertEqual(issued.headers["cache-control"], "no-store")
                token = issued.json()["invitation"]
                login("other_teacher")
                self.assertEqual(client.post(path).status_code, 404)
                client.post("/api/auth/logout")
                self.assertEqual(client.post(path).status_code, 401)
                payload = {"username": "demo_student", "password": password, "invitation": token}
                self.assertEqual(client.post("/api/auth/register", json=payload).status_code, 201)
                self.assertEqual(client.post("/api/auth/register", json={
                    **payload, "username": "other_student"}).status_code, 403)
                login("demo_student")
                self.assertEqual(client.post(path).status_code, 403)
                self.assertEqual(client.get("/api/groups").json(), [group])
                login("demo_teacher")
                self.assertEqual(client.get(f"/api/groups/{group['id']}/members").json()[0]["username"],
                                 "demo_student")

    def test_legacy_invitation_survives_additive_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.db"
            db.initialize_database(database)
            with db.connection(database) as conn:
                conn.execute("CREATE TABLE student_invitations (token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL, used_at INTEGER)")
                conn.execute("INSERT INTO student_invitations VALUES (?, ?, NULL)",
                             (invitations.digest("synthetic-old-token"), 4102444800))
            with TestClient(create_app(database_path=database, invitation_required=True)) as client:
                self.assertEqual(client.post("/api/auth/register", json={
                    "username": "demo_student", "password": "synthetic-password",
                    "invitation": "synthetic-old-token"}).status_code, 201)
