"""API checks without external databases or a running server."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from practicum.app import create_app


class PracticumApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        database = Path(self.temporary_directory.name) / "test.db"
        self.client = TestClient(create_app(database_path=database, teacher_key="secret-for-testing"))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temporary_directory.cleanup()

    def create_assignment(self):
        return self.client.post(
            "/api/assignments",
            headers={"X-Teacher-Key": "secret-for-testing"},
            json={"title": "Простые циклы", "subject": "Информатика", "description": "Напишите программу, которая выведет числа от 1 до 10."},
        )

    def test_homepage_and_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertIn("Практикум", self.client.get("/").text)
        self.assertIn("renderAssignments", self.client.get("/assets/app.js").text)

    def test_teacher_key_required_for_creation(self):
        response = self.client.post("/api/assignments", json={"title": "Задание", "subject": "Информатика", "description": "Описание задания длиной десять символов"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/api/assignments").json(), [])

    def test_teacher_can_publish_assignment(self):
        response = self.create_assignment()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["title"], "Простые циклы")
        self.assertEqual(len(self.client.get("/api/assignments").json()), 1)

    def test_student_can_submit_and_teacher_can_read(self):
        assignment_id = self.create_assignment().json()["id"]
        response = self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "Тестовый ученик", "answer": "for i in range(1, 11): print(i)"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get(f"/api/assignments/{assignment_id}/submissions").status_code, 401)
        teacher_result = self.client.get(
            f"/api/assignments/{assignment_id}/submissions",
            headers={"X-Teacher-Key": "secret-for-testing"},
        )
        self.assertEqual(teacher_result.status_code, 200)
        self.assertEqual(teacher_result.json()[0]["student_name"], "Тестовый ученик")

    def test_nonexistent_assignment_returns_not_found(self):
        response = self.client.post(
            "/api/assignments/1234/submissions",
            json={"student_name": "Тестовый ученик", "answer": "42"},
        )
        self.assertEqual(response.status_code, 404)

    def test_blank_submission_is_rejected(self):
        assignment_id = self.create_assignment().json()["id"]
        response = self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "Тестовый ученик", "answer": "   "},
        )
        self.assertEqual(response.status_code, 422)

    def test_whitespace_cannot_bypass_min_length(self):
        response = self.client.post(
            "/api/assignments",
            headers={"X-Teacher-Key": "secret-for-testing"},
            json={"title": "a  ", "subject": "IT", "description": "Текст с достаточной длиной"},
        )
        self.assertEqual(response.status_code, 422)

    def test_search_and_subject_filter_are_case_insensitive(self):
        self.create_assignment()
        self.client.post(
            "/api/assignments",
            headers={"X-Teacher-Key": "secret-for-testing"},
            json={"title": "Реки России", "subject": "География", "description": "Опишите основные реки европейской части страны."},
        )
        response = self.client.get("/api/assignments", params={"q": "РЕКИ", "subject": "география"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["title"], "Реки России")

    def test_search_query_length_is_limited(self):
        self.create_assignment()
        self.assertEqual(self.client.get("/api/assignments", params={"q": "x" * 121}).status_code, 422)

    def test_csv_export_requires_teacher_key_and_returns_utf8(self):
        import csv
        import io

        assignment_id = self.create_assignment().json()["id"]
        self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "Ученик", "answer": "Ответ с кириллицей"},
        )
        url = f"/api/assignments/{assignment_id}/submissions.csv"
        self.assertEqual(self.client.get(url).status_code, 401)
        response = self.client.get(url, headers={"X-Teacher-Key": "secret-for-testing"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(bytes.fromhex("efbbbf")))
        self.assertIn("attachment;", response.headers["content-disposition"])
        records = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(records[1][2:4], ["Ученик", "Ответ с кириллицей"])

    def test_csv_export_escapes_formula_and_handles_empty(self):
        import csv
        import io

        assignment_id = self.create_assignment().json()["id"]
        url = f"/api/assignments/{assignment_id}/submissions.csv"
        headers = {"X-Teacher-Key": "secret-for-testing"}
        empty = self.client.get(url, headers=headers)
        self.assertEqual(len(list(csv.reader(io.StringIO(empty.content.decode("utf-8-sig"))))), 1)
        self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "=SUM(1,1)", "answer": "  +HYPERLINK(1,2)"},
        )
        response = self.client.get(url, headers=headers)
        records = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(records[1][2], "'=SUM(1,1)")
        # SubmissionCreate strips outer whitespace before the CSV exporter receives it.
        self.assertEqual(records[1][3], "'+HYPERLINK(1,2)")
        from practicum.export import safe_cell
        self.assertEqual(safe_cell("  +HYPERLINK(1,2)"), "'  +HYPERLINK(1,2)")
        self.assertEqual(self.client.get("/api/assignments/99999/submissions.csv", headers=headers).status_code, 404)
