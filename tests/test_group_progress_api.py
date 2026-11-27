"""Real HTTP and SQLite regression coverage for group progress reports."""
import csv
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum import assignment_audiences, db, groups
from practicum.app import create_app
from practicum.passwords import hash_password


class GroupProgressApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "report.db"
        self.client = self.enterContext(TestClient(create_app(
            database_path=self.database, teacher_key="synthetic-key",
            session_cookie_secure=False, legacy_teacher_key_enabled=True,
        )))
        self.password = "synthetic-password-123"
        encoded = hash_password(self.password)
        self.users = {
            name: db.create_user(self.database, name, encoded, role)["id"]
            for name, role in [
                ("teacher_one", "teacher"), ("teacher_two", "teacher"),
                ("demo_one", "student"), ("demo_two", "student"), ("demo_former", "student"),
                ("=demo_formula", "student"),
            ]
        }
        owner = self.users["teacher_one"]
        self.group = groups.create_group(self.database, owner, "=Демо 7А")["id"]
        other = groups.create_group(self.database, owner, "Демо 7Б")["id"]
        foreign = groups.create_group(self.database, self.users["teacher_two"], "Демо 8А")["id"]
        for name in ("demo_one", "demo_two", "demo_former", "=demo_formula"):
            groups.add_member(self.database, owner, self.group, name)
        groups.add_member(self.database, owner, other, "demo_one")
        groups.add_member(self.database, self.users["teacher_two"], foreign, "demo_one")

        def task(group_ids, due=None, teacher=owner):
            return assignment_audiences.create(self.database, teacher, group_ids, "Демо задание",
                                               "Информатика", "Демонстрационное условие", due)["id"]

        self.first = task([self.group, other], "2000-01-01T00:00:00Z")
        self.second = task([self.group])
        archived = task([self.group])
        db.set_assignment_archived(self.database, archived, True)
        public = db.add_assignment(self.database, "Общее задание", "IT", "Демонстрационное условие")["id"]
        unrelated = task([foreign], teacher=self.users["teacher_two"])
        for assignment_id in (self.first, self.second, archived, public, unrelated):
            db.add_submission(self.database, assignment_id, "anonymous", "secret answer")
            db.add_submission(self.database, assignment_id, "demo_former", "secret answer", self.users["demo_former"])
        groups.remove_member(self.database, owner, self.group, self.users["demo_former"])
        old = self.submit(self.first, "demo_one")
        db.review_submission(self.database, self.first, old, "accepted", "secret comment")
        self.submit(self.first, "demo_one")
        current = self.submit(self.second, "demo_one")
        db.review_submission(self.database, self.second, current, "accepted", "secret comment")
        current = self.submit(self.first, "demo_two")
        db.review_submission(self.database, self.first, current, "revision", "secret comment")
        self.url = f"/api/groups/{self.group}/progress"

    def submit(self, assignment_id, username):
        return db.add_submission(self.database, assignment_id, username, "secret answer", self.users[username])["id"]

    def login(self, name):
        self.client.cookies.clear()
        result = self.client.post("/api/auth/login", json={"username": name, "password": self.password})
        self.assertEqual(result.status_code, 200, result.text)

    def test_report_is_owner_only_and_excludes_unrelated_data(self):
        for suffix in ("", ".csv"):
            self.client.cookies.clear()
            self.assertEqual(self.client.get(self.url + suffix, headers={"X-Teacher-Key": "synthetic-key"}).status_code, 401)
            self.login("demo_one")
            self.assertEqual(self.client.get(self.url + suffix).status_code, 403)
            self.login("teacher_two")
            self.assertEqual(self.client.get(self.url + suffix).status_code, 404)
        self.login("teacher_one")
        result = self.client.get(self.url)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotIn("secret", result.text)
        self.assertNotIn("demo_former", result.text)
        report = result.json()
        self.assertEqual(report["student_count"], 3)
        self.assertEqual(report["assignment_count"], 2)
        self.assertEqual(report["summary"], {"total": 6, "accepted": 1, "pending": 1,
                                              "revision": 1, "missing": 3, "overdue_missing": 1})
        self.assertEqual([a["id"] for a in report["assignments"]], [self.first, self.second])

    def test_csv_matches_report_and_neutralizes_formulas(self):
        self.login("teacher_one")
        result = self.client.get(self.url + ".csv")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertIn("attachment", result.headers["content-disposition"])
        self.assertTrue(result.content.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(result.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[1], ["'=Демо 7А", "'=demo_formula", "2", "0", "0", "0", "2", "1"])
        self.assertEqual(rows[2][1:], ["demo_one", "2", "1", "1", "0", "0", "0"])
        self.assertNotIn("secret", result.text)

    def test_empty_group_and_missing_group(self):
        self.login("teacher_one")
        empty = groups.create_group(self.database, self.users["teacher_one"], "Пустая группа")["id"]
        result = self.client.get(f"/api/groups/{empty}/progress")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["students"], [])
        self.assertEqual(result.json()["assignments"], [])
        self.assertEqual(self.client.get("/api/groups/999999/progress").status_code, 404)
