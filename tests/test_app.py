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


    def test_assignment_pages_have_stable_order_and_no_overlap(self):
        headers = {"X-Teacher-Key": "secret-for-testing"}
        for title in ("Яблоко", "банан", "Арбуз", "банан"):
            response = self.client.post("/api/assignments", headers=headers,
                json={"title": title, "subject": "Информатика",
                      "description": "Проверочное задание для пагинации"})
            self.assertEqual(response.status_code, 201)
        all_items = self.client.get("/api/assignments").json()
        first = self.client.get("/api/assignments", params={"limit": 2}).json()
        second = self.client.get("/api/assignments", params={"limit": 2, "offset": 2}).json()
        self.assertEqual(first + second, all_items)
        self.assertEqual(self.client.get("/api/assignments",
            params={"sort": "oldest"}).json(), list(reversed(all_items)))
        titles = [item["title"] for item in self.client.get("/api/assignments",
            params={"sort": "title"}).json()]
        self.assertEqual(titles, ["Арбуз", "банан", "банан", "Яблоко"])
        self.assertEqual(self.client.get("/api/assignments",
            params={"limit": 2, "offset": 100}).json(), [])

    def test_assignment_pagination_validates_inputs(self):
        self.create_assignment()
        for params in ({"limit": 0}, {"limit": 101}, {"limit": -1},
                       {"offset": -1}, {"offset": "no"}, {"sort": "drop table"}):
            self.assertEqual(self.client.get("/api/assignments",
                params=params).status_code, 422, params)

    def test_assignment_pagination_filters_before_slicing_and_protects_archive(self):
        headers = {"X-Teacher-Key": "secret-for-testing"}
        first = self.create_assignment().json()["id"]
        self.client.post("/api/assignments", headers=headers,
            json={"title": "История рек", "subject": "География",
                  "description": "Рассмотрите основные реки России"})
        archived = self.client.patch(f"/api/assignments/{first}/archive",
            headers=headers, json={"archived": True})
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(len(self.client.get("/api/assignments",
            params={"limit": 1}).json()), 1)
        self.assertEqual(self.client.get("/api/assignments",
            params={"subject": "информатика", "limit": 1}).json(), [])
        self.assertEqual(self.client.get("/api/assignments",
            params={"include_archived": True, "limit": 1}).status_code, 401)
        restored_view = self.client.get("/api/assignments",
            headers=headers, params={"include_archived": True, "sort": "oldest", "limit": 1})
        self.assertEqual(restored_view.status_code, 200)
        self.assertEqual(restored_view.json()[0]["id"], first)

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

    def test_archive_requires_teacher_key_and_preserves_submissions(self):
        assignment_id = self.create_assignment().json()["id"]
        url = f"/api/assignments/{assignment_id}/archive"
        self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "Тестовый ученик", "answer": "Решение"},
        )
        self.assertEqual(self.client.patch(url, json={"archived": True}).status_code, 401)
        self.assertEqual(self.client.patch(url, headers={"X-Teacher-Key": "wrong"}, json={"archived": True}).status_code, 401)
        headers = {"X-Teacher-Key": "secret-for-testing"}
        response = self.client.patch(url, headers=headers, json={"archived": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["archived"], 1)
        self.assertEqual(self.client.get("/api/assignments").json(), [])
        self.assertEqual(self.client.get("/api/assignments", params={"include_archived": True}).status_code, 401)
        archived = self.client.get("/api/assignments", params={"include_archived": True}, headers=headers).json()
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0]["archived"], 1)
        self.assertEqual(
            self.client.post(f"/api/assignments/{assignment_id}/submissions",
                json={"student_name": "Ученик", "answer": "Поздний ответ"}).status_code, 404
        )
        self.assertEqual(len(self.client.get(f"/api/assignments/{assignment_id}/submissions", headers=headers).json()), 1)
        self.assertEqual(self.client.patch(url, headers=headers, json={"archived": False}).json()["archived"], 0)
        self.assertEqual(len(self.client.get("/api/assignments").json()), 1)

    def test_archive_validation_and_missing_assignment(self):
        headers = {"X-Teacher-Key": "secret-for-testing"}
        self.assertEqual(self.client.patch("/api/assignments/999/archive", headers=headers, json={"archived": True}).status_code, 404)
        assignment_id = self.create_assignment().json()["id"]
        url = f"/api/assignments/{assignment_id}/archive"
        self.assertEqual(self.client.patch(url, headers=headers, json={"archived": "maybe"}).status_code, 422)

    def test_existing_database_is_migrated_without_data_loss(self):
        import sqlite3
        from practicum import db

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with sqlite3.connect(path) as connection:
                connection.execute(
                    "CREATE TABLE assignments (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
                    "subject TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL)"
                )
                connection.execute(
                    "INSERT INTO assignments VALUES (1, 'Старое задание', 'Математика', "
                    "'Текст старого задания', '2026-01-01')"
                )
            db.initialize_database(path)
            db.initialize_database(path)
            items = db.list_assignments(path)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["archived"], 0)
            self.assertEqual(db.set_assignment_archived(path, 1, True)["archived"], 1)
            self.assertEqual(db.list_assignments(path), [])

    def test_deadline_normalizes_offset_and_survives_listing(self):
        payload = {"title": "Сроки сдачи", "subject": "Информатика",
                   "description": "Решите задачу до указанного срока.",
                   "due_at": "2026-12-01T15:30:00+03:00"}
        response = self.client.post("/api/assignments",
            headers={"X-Teacher-Key": "secret-for-testing"}, json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["due_at"], "2026-12-01T12:30:00Z")
        self.assertEqual(self.client.get("/api/assignments").json()[0]["due_at"],
                         "2026-12-01T12:30:00Z")

    def test_deadline_is_optional_and_naive_dates_are_rejected(self):
        self.assertIsNone(self.create_assignment().json()["due_at"])
        for due_at in ("2026-12-01T12:30:00", "not-a-date"):
            response = self.client.post("/api/assignments",
                headers={"X-Teacher-Key": "secret-for-testing"},
                json={"title": "Проверка срока", "subject": "Информатика",
                      "description": "Описание проверочного задания", "due_at": due_at})
            self.assertEqual(response.status_code, 422)

    def test_legacy_assignment_migration_adds_nullable_deadline(self):
        import sqlite3
        from practicum import db
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with sqlite3.connect(path) as connection:
                connection.execute("CREATE TABLE assignments (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
                                   "subject TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')))")
                connection.execute("INSERT INTO assignments VALUES (1, 'Старое', 'IT', 'Описание', '2026-01-01')")
            db.initialize_database(path)
            db.initialize_database(path)
            self.assertIsNone(db.list_assignments(path)[0]["due_at"])
            self.assertEqual(db.add_assignment(path, "Новое", "IT", "Описание",
                             "2026-12-01T12:30:00Z")["due_at"], "2026-12-01T12:30:00Z")

    def test_review_requires_teacher_and_is_scoped_to_assignment(self):
        first = self.create_assignment().json()["id"]
        second = self.create_assignment().json()["id"]
        submission = self.client.post(
            f"/api/assignments/{first}/submissions",
            json={"student_name": "Демо ученик", "answer": "Тестовое решение"},
        ).json()
        endpoint = f"/api/assignments/{first}/submissions/{submission['id']}/review"
        headers = {"X-Teacher-Key": "secret-for-testing"}
        payload = {"review_status": "accepted", "teacher_comment": "  Отлично!  "}
        self.assertEqual(self.client.patch(endpoint, json=payload).status_code, 401)
        self.assertEqual(self.client.patch(endpoint, headers={"X-Teacher-Key": "wrong"},
                                           json=payload).status_code, 401)
        self.assertEqual(self.client.patch(
            f"/api/assignments/{second}/submissions/{submission['id']}/review",
            headers=headers, json=payload).status_code, 404)
        reviewed = self.client.patch(endpoint, headers=headers, json=payload)
        self.assertEqual(reviewed.status_code, 200)
        self.assertEqual(reviewed.json()["teacher_comment"], "Отлично!")
        self.assertEqual(reviewed.json()["review_status"], "accepted")
        stored = self.client.get(f"/api/assignments/{first}/submissions", headers=headers).json()
        self.assertEqual(stored[0]["review_status"], "accepted")
        self.assertEqual(stored[0]["teacher_comment"], "Отлично!")

    def test_review_validates_status_and_revision_comment(self):
        assignment_id = self.create_assignment().json()["id"]
        submission_id = self.client.post(
            f"/api/assignments/{assignment_id}/submissions",
            json={"student_name": "Ученик", "answer": "42"},
        ).json()["id"]
        url = f"/api/assignments/{assignment_id}/submissions/{submission_id}/review"
        headers = {"X-Teacher-Key": "secret-for-testing"}
        self.assertEqual(self.client.patch(url, headers=headers,
                         json={"review_status": "unknown"}).status_code, 422)
        self.assertEqual(self.client.patch(url, headers=headers,
                         json={"review_status": "revision", "teacher_comment": "  "}).status_code, 422)
        self.assertEqual(self.client.patch(url, headers=headers,
                         json={"review_status": "accepted", "teacher_comment": "x" * 2001}).status_code, 422)
        self.assertEqual(self.client.patch(url, headers=headers,
                         json={"review_status": "revision", "teacher_comment": "Поправь цикл"}).status_code, 200)
        self.assertEqual(self.client.patch(url, headers=headers,
                         json={"review_status": "pending", "teacher_comment": ""}).status_code, 200)

    def test_existing_submissions_migrate_with_review_defaults(self):
        import sqlite3
        from practicum import db

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE assignments (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
                             "subject TEXT NOT NULL, description TEXT NOT NULL, "
                             "created_at TEXT NOT NULL DEFAULT (datetime('now')))")
                conn.execute("CREATE TABLE submissions (id INTEGER PRIMARY KEY, "
                             "assignment_id INTEGER NOT NULL REFERENCES assignments(id), "
                             "student_name TEXT NOT NULL, answer TEXT NOT NULL, "
                             "submitted_at TEXT NOT NULL DEFAULT (datetime('now')))")
                conn.execute("INSERT INTO assignments (id,title,subject,description) "
                             "VALUES (1,'Старое','IT','Описание')")
                conn.execute("INSERT INTO submissions (id,assignment_id,student_name,answer) "
                             "VALUES (1,1,'Демо','Сохранённый ответ')")
            db.initialize_database(path)
            db.initialize_database(path)
            saved = db.list_submissions(path, 1)[0]
            self.assertEqual(saved["answer"], "Сохранённый ответ")
            self.assertEqual(saved["review_status"], "pending")
            self.assertEqual(saved["teacher_comment"], "")
            self.assertEqual(db.review_submission(path, 1, 1, "accepted", "Проверено")["review_status"], "accepted")
