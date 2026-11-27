"""End-to-end HTTP access checks using only synthetic accounts and SQLite."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import db, groups
from practicum.app import create_app
from practicum.passwords import hash_password


class AssignmentAudienceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "test.db"
        self.password = "synthetic-password-123"
        self.key = {"X-Teacher-Key": "synthetic-key"}
        self.client = self.enterContext(TestClient(self.app()))
        encoded = hash_password(self.password)
        self.users = {
            name: db.create_user(self.database, name, encoded, role)
            for name, role in [
                ("teacher_one", "teacher"), ("teacher_two", "teacher"),
                ("student_one", "student"), ("student_two", "student"),
                ("student_outside", "student"),
            ]
        }
        self.first = groups.create_group(self.database, self.users["teacher_one"]["id"], "Демо 7А")["id"]
        self.second = groups.create_group(self.database, self.users["teacher_one"]["id"], "Демо 7Б")["id"]
        self.foreign = groups.create_group(self.database, self.users["teacher_two"]["id"], "Демо 8А")["id"]
        groups.add_member(self.database, self.users["teacher_one"]["id"], self.first, "student_one")
        groups.add_member(self.database, self.users["teacher_one"]["id"], self.second, "student_two")
        self.public = db.add_assignment(self.database, "Общее задание", "Информатика", "Демонстрационное условие")["id"]

    def app(self):
        return create_app(database_path=self.database, teacher_key="synthetic-key",
                          session_cookie_secure=False, anonymous_submissions_enabled=True,
                          legacy_teacher_key_enabled=True, invitation_required=False)

    def login(self, username):
        self.client.cookies.clear()
        response = self.client.post("/api/auth/login", json={"username": username, "password": self.password})
        self.assertEqual(response.status_code, 200, response.text)

    def create(self, ids, headers=None):
        return self.client.post("/api/assignments", headers=headers, json={
            "title": "Групповое задание", "subject": "Информатика",
            "description": "Демонстрационное условие", "group_ids": ids,
        })

    def scoped(self):
        self.login("teacher_one")
        response = self.create([self.first, self.second, self.first])
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["group_ids"], sorted([self.first, self.second]))
        return response.json()["id"]

    def ids(self, suffix=""):
        response = self.client.get("/api/assignments" + suffix)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return [item["id"] for item in response.json()]

    def submit(self, assignment_id):
        return self.client.post(f"/api/assignments/{assignment_id}/submissions", json={
            "student_name": "synthetic", "answer": "Демонстрационный ответ",
        })

    def test_group_creation_validation_and_atomicity(self):
        self.assertEqual(self.create([self.first], self.key).status_code, 401)
        self.login("student_one")
        self.assertEqual(self.create([self.first], self.key).status_code, 403)
        self.login("teacher_one")
        for invalid in ([self.first, self.foreign], [999999]):
            self.assertEqual(self.create(invalid).status_code, 404)
        for invalid in ([0], [True], ["1"], [self.first] * 51):
            self.assertEqual(self.create(invalid).status_code, 422)
        self.assertEqual(self.ids(), [self.public])
        self.assertEqual(len(db.list_assignments(self.database)), 1)

    def test_visibility_search_and_pagination(self):
        scoped = self.scoped()
        self.assertEqual(self.ids(), [scoped, self.public])
        for username in ("student_one", "student_two"):
            self.login(username)
            self.assertEqual(self.ids("?limit=1"), [scoped])
            self.assertEqual(self.ids("?offset=1&limit=1"), [self.public])
        for username in ("student_outside", "teacher_two"):
            self.login(username)
            self.assertEqual(self.ids("?limit=1"), [self.public])
            self.assertEqual(self.ids("?q=Групповое"), [])
        self.client.cookies.clear()
        self.assertEqual(self.ids(), [self.public])
        self.assertEqual(self.ids("?limit=1"), [self.public])

    def test_submission_and_teacher_routes_are_isolated(self):
        scoped = self.scoped()
        self.client.cookies.clear()
        self.assertEqual(self.submit(scoped).status_code, 404)
        self.assertEqual(self.submit(self.public).status_code, 201)
        self.login("student_outside")
        self.assertEqual(self.submit(scoped).status_code, 404)
        self.login("student_one")
        response = self.submit(scoped)
        self.assertEqual(response.status_code, 201, response.text)
        submission_id = response.json()["id"]
        base = f"/api/assignments/{scoped}"
        for username in ("teacher_two", None):
            if username:
                self.login(username)
            else:
                self.client.cookies.clear()
            self.assertEqual(self.client.get(base + "/submissions", headers=self.key).status_code, 404)
            self.assertEqual(self.client.get(base + "/submissions.csv", headers=self.key).status_code, 404)
            self.assertEqual(self.client.patch(base + "/archive", headers=self.key,
                                               json={"archived": True}).status_code, 404)
            self.assertEqual(self.client.patch(base + f"/submissions/{submission_id}/review", headers=self.key,
                                               json={"review_status": "accepted"}).status_code, 404)
        self.login("teacher_one")
        self.assertEqual(self.client.get(base + "/submissions").status_code, 200)
        self.assertEqual(self.client.get(base + "/submissions.csv").status_code, 200)
        self.assertEqual(self.client.patch(base + f"/submissions/{submission_id}/review",
                                           json={"review_status": "accepted"}).status_code, 200)
        self.assertEqual(self.client.patch(base + "/archive", json={"archived": True}).status_code, 200)
        self.assertIn(scoped, self.ids("?include_archived=true"))
        self.login("student_one")
        self.assertEqual(self.submit(scoped).status_code, 404)

    def test_membership_removal_preserves_own_history_and_restart(self):
        scoped = self.scoped()
        self.login("student_one")
        self.assertEqual(self.submit(scoped).status_code, 201)
        groups.remove_member(self.database, self.users["teacher_one"]["id"], self.first,
                             self.users["student_one"]["id"])
        self.assertEqual(self.ids(), [self.public])
        self.assertEqual(self.submit(scoped).status_code, 404)
        history = self.client.get("/api/me/submissions").json()
        self.assertEqual([item["assignment_id"] for item in history], [scoped])
        with TestClient(self.app()) as restarted:
            self.assertEqual(restarted.get("/api/assignments").json()[0]["id"], self.public)
            self.assertEqual(restarted.post("/api/auth/login", json={
                "username": "student_two", "password": self.password,
            }).status_code, 200)
            self.assertEqual([item["id"] for item in restarted.get("/api/assignments").json()],
                             [scoped, self.public])
