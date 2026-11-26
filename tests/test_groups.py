"""Group API checks against a temporary SQLite database and synthetic accounts."""
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from practicum import groups
from practicum.db import connection
from practicum.group_api import router_for


class GroupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "test.db"
        with connection(self.database) as conn:
            conn.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT)")
            conn.executemany("INSERT INTO users VALUES (?, ?, ?)", [
                (1, "demo_teacher", "teacher"), (2, "other_teacher", "teacher"),
                (3, "demo_student", "student"), (4, "other_student", "student"),
            ])
        groups.initialize(self.database)
        groups.initialize(self.database)
        accounts = {str(i): {"id": i, "role": "teacher" if i <= 2 else "student"} for i in range(1, 5)}
        app = FastAPI()
        app.include_router(router_for(self.database, accounts.get, "test_session"))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def as_user(self, user_id):
        self.client.cookies.clear()
        if user_id is not None:
            self.client.cookies.set("test_session", str(user_id))

    def create_group(self, name="Демо 7А"):
        response = self.client.post("/api/groups", json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_requires_session_and_teacher_role(self):
        self.assertEqual(self.client.get("/api/groups", headers={"X-Teacher-Key": "demo"}).status_code, 401)
        self.as_user(3)
        self.assertEqual(self.client.post("/api/groups", json={"name": "Demo"}).status_code, 403)
        self.assertEqual(self.client.get("/api/groups/1/members").status_code, 403)

    def test_names_are_unique_per_teacher_and_trimmed(self):
        self.as_user(1)
        self.create_group("  Демо 7А  ")
        self.assertEqual(self.client.post("/api/groups", json={"name": "демо 7а"}).status_code, 409)
        self.assertEqual(self.client.post("/api/groups", json={"name": "   "}).status_code, 422)
        self.assertEqual(self.client.get("/api/groups").json()[0]["name"], "Демо 7А")
        self.as_user(2)
        self.create_group()
        self.assertEqual(len(self.client.get("/api/groups").json()), 1)

    def test_membership_is_private_and_idempotent(self):
        self.as_user(1)
        group_id = self.create_group()
        url = f"/api/groups/{group_id}/members"
        for _ in range(2):
            result = self.client.post(url, json={"username": " DEMO_STUDENT "})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {"id": 3, "username": "demo_student"})
        self.assertEqual(len(self.client.get(url).json()), 1)
        self.assertEqual(self.client.post(url, json={"username": "other_teacher"}).status_code, 404)
        self.as_user(2)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, json={"username": "other_student"}).status_code, 404)
        self.assertEqual(self.client.delete(url + "/3").status_code, 404)
        self.as_user(4)
        self.assertEqual(self.client.get("/api/groups").json(), [])
        self.as_user(3)
        result = self.client.get("/api/groups")
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual([g["id"] for g in result.json()], [group_id])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.as_user(1)
        for _ in range(2):
            self.assertEqual(self.client.delete(url + "/3").status_code, 204)
        self.as_user(3)
        self.assertEqual(self.client.get("/api/groups").json(), [])
