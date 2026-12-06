import csv
import hashlib
import html
import io
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from saldo import create_app, db
from saldo.domain import money, parse_csv


class ApplicationTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "test.sqlite3"
        self.config = {
            "DATABASE": self.database,
            "TESTING": True,
            "AUTO_SEED": False,
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def csrf(self, client=None):
        client = client or self.client
        response = client.get("/operations/new")
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def add(self, date, category, amount, **other):
        payload = {
            "date": date, "type": "expense", "category": category,
            "amount": amount, "comment": "Проверка", "csrf_token": self.csrf(),
        }
        return self.client.post("/operations/new", data=payload | other)

    def upload(self, content, filename="report.csv", client=None):
        client = client or self.client
        return client.post("/operations/import/preview", data={
            "csrf_token": self.csrf(client), "file": (io.BytesIO(content), filename),
        })

    def confirm(self, preview, client=None):
        client = client or self.client
        token = re.search(rb'name="token" value="([^"]+)"', preview.data)[1].decode()
        return client.post("/operations/import/confirm", data={
            "csrf_token": self.csrf(client), "token": token,
        })

    def counts(self):
        with sqlite3.connect(self.database) as conn:
            return tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                         for table in ("operations", "categories", "import_batches"))

    def test_expense_shares_and_inclusive_filters(self):
        self.assertEqual(self.add("2026-03-01", "Жильё", "3000").status_code, 303)
        self.assertEqual(self.add("2026-03-31", "Транспорт", "1000").status_code, 303)
        self.assertEqual(self.add("2026-04-01", "Досуг", "700").status_code, 303)
        page = self.client.get("/?start=2026-03-01&end=2026-03-31")
        self.assertEqual(page.status_code, 200)
        self.assertIn("75,00\u00a0%", page.text)
        self.assertIn("25,00\u00a0%", page.text)
        self.assertNotIn("Досуг", page.text)
        income = self.client.get("/?start=2026-03-01&end=2026-03-31&type=income")
        self.assertIn("За этот период нет доходов", income.text)

    def test_compare_and_export_aggregates(self):
        self.add("2026-03-01", "Жильё", "4000")
        self.add("2026-04-01", "Жильё", "5000")
        self.add("2026-04-02", " =2+2", "0,05", type="income")
        query = "?start=2026-04-01&end=2026-04-30&base_start=2026-03-01&base_end=2026-03-31"
        comparison = self.client.get("/dynamics" + query)
        self.assertIn(money(100000, signed=True), comparison.text)
        self.assertIn("+25,00\u00a0%", comparison.text)
        self.assertIn("нет базы сравнения", comparison.text)
        export = self.client.get("/dynamics/export.csv" + query)
        self.assertEqual(export.status_code, 200)
        rows = list(csv.reader(io.StringIO(export.data.decode("utf-8-sig")), delimiter=";"))
        self.assertIn(["Итого", "Расходы", "5000,00", "4000,00", "1000,00", "25,00"], rows)
        self.assertIn(["Доход", "'=2+2", "0,05", "0,00", "0,05", "нет базы сравнения"], rows)
        invalid = "/dynamics/export.csv?start=2026-04-30&end=2026-04-01"
        self.assertEqual(self.client.get(invalid).status_code, 400)

    def test_errors_are_inline_and_do_not_change_db(self):
        self.add("2026-04-01", "Жильё", "300")
        response = self.add("2026-04-31", "Жильё", "0.001", comment="")
        self.assertEqual(response.status_code, 422)
        for field in ("date", "amount", "comment"):
            self.assertIn(f'id="{field}-error"', response.text)
        self.assertEqual(self.counts(), (1, 1, 0))
        self.assertEqual(self.client.post("/operations/new").status_code, 400)
        self.assertEqual(self.counts(), (1, 1, 0))

    def test_invalid_csv_leaves_database_unchanged(self):
        response = self.upload((db.EXAMPLES / "invalid.csv").read_bytes(), "invalid.csv")
        self.assertEqual(response.status_code, 422)
        self.assertIn("Строка 3", response.text)
        self.assertIn("Строка 4", response.text)
        self.assertNotIn("Подтвердить импорт", response.text)
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_preview_confirmation_and_file_conflicts(self):
        row = "2026-04-01,expense,Продукты,100.10,Одинаковая операция\n"
        content = (",".join(("date", "type", "category", "amount", "comment"))
                   + "\n" + row + row).encode()
        first = self.upload(content)
        second = self.upload(content, "renamed.csv")
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(self.counts(), (0, 0, 0))
        self.assertEqual(self.confirm(first, client=self.app.test_client()).status_code, 409)
        self.assertEqual(self.confirm(first).status_code, 303)
        self.assertEqual(self.counts(), (2, 1, 1))
        self.assertEqual(self.confirm(second).status_code, 409)
        self.assertEqual(self.confirm(first).status_code, 409)
        self.assertEqual(self.upload(content, "again.csv").status_code, 409)
        self.assertEqual(self.counts(), (2, 1, 1))

    def test_import_confirmation_is_atomic_if_database_rejects_a_row(self):
        content = (db.EXAMPLES / "valid.csv").read_bytes()
        preview = self.upload(content)
        self.assertEqual(preview.status_code, 200)
        with sqlite3.connect(self.database) as conn:
            conn.execute("""
                CREATE TRIGGER reject_income BEFORE INSERT ON operations
                WHEN NEW.type = 'income'
                BEGIN SELECT RAISE(ABORT, 'test rejection'); END
            """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.confirm(preview)
        self.assertEqual(self.counts(), (0, 0, 0))
        with sqlite3.connect(self.database) as conn:
            conn.execute("DROP TRIGGER reject_income")
        self.assertEqual(self.confirm(preview).status_code, 303)
        self.assertEqual(self.counts(), (2, 2, 1))

    def test_restart_preserves_data_and_deletion_requires_confirmation(self):
        self.add("2026-04-01", "Жильё", "3000")
        fresh_app = create_app(self.config)
        fresh_client = fresh_app.test_client()
        self.assertIn("3\u202f000,00", fresh_client.get("/").text)
        self.assertEqual(fresh_client.get("/operations/1/delete").status_code, 200)
        self.assertEqual(self.counts(), (1, 1, 0))
        self.assertEqual(fresh_client.post("/operations/1/delete").status_code, 400)
        deleted = fresh_client.post("/operations/1/delete", data={"csrf_token": self.csrf(fresh_client)})
        self.assertEqual(deleted.status_code, 303)
        self.assertIn("Операций пока нет", fresh_client.get("/operations").text)

    def test_demo_seed_runs_once_and_never_resurrects_deleted_rows(self):
        app = create_app(self.config | {"AUTO_SEED": True})
        self.assertEqual(self.counts(), (40, 9, 0))
        self.assertIn("Учебные данные", app.test_client().get("/").text)
        with sqlite3.connect(self.database) as conn:
            actual = dict(conn.execute("SELECT type, count(*) FROM categories GROUP BY type"))
            self.assertEqual(actual, {"income": 3, "expense": 6})
            self.assertEqual(conn.execute(
                "SELECT count(DISTINCT substr(date, 1, 7)) FROM operations"
            ).fetchone()[0], 4)
            conn.execute("DELETE FROM operations WHERE id = 1")
        create_app(self.config | {"AUTO_SEED": True})
        seeded = app.test_cli_runner().invoke(args=["seed-demo"])
        self.assertEqual(seeded.exit_code, 0)
        self.assertEqual(self.counts(), (39, 9, 0))

    def test_existing_demo_import_is_excluded_without_deleting_operations(self):
        create_app(self.config | {"AUTO_SEED": True})
        content = db.DEMO_FILE.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        records, errors = parse_csv(content)
        self.assertFalse(errors)
        with self.app.app_context():
            conn = db.connection()
            with conn:
                batch = conn.execute(
                    "INSERT INTO import_batches (filename, imported_at, row_count, file_hash) "
                    "VALUES (?, ?, ?, ?)",
                    ("copy.csv", "2026-04-30T12:00:00+00:00", len(records),
                     hashlib.sha256(content).hexdigest()),
                )
                for record in records:
                    db.insert_operation(conn, record, batch_id=batch.lastrowid)

        self.assertEqual(self.counts(), (80, 9, 1))
        structure = self.client.get("/")
        self.assertIn("237\u202f050,00", structure.text)
        self.assertNotIn("474\u202f100,00", structure.text)
        monthly_page = self.client.get("/dynamics")
        data = re.search(r'id="monthly-chart" data-chart="([^"]+)"', monthly_page.text)[1]
        months = json.loads(html.unescape(data))
        self.assertEqual([row["label"] for row in months], [
            "янв. 2026", "февр. 2026", "мар. 2026", "апр. 2026",
        ])
        self.assertEqual((months[-1]["income"], months[-1]["expense"]), (10_430_000, 6_275_000))
        self.assertIn("Повтор учебного набора", self.client.get("/operations").text)
        self.assertEqual(self.counts(), (80, 9, 1))

        self.add("2026-01-04", "Жильё", "26000", comment="Учебная оплата аренды")
        self.assertIn("263\u202f050,00", self.client.get("/").text)
        self.assertEqual(self.counts(), (81, 9, 1))

    def test_seed_and_import_share_the_demo_file_identity(self):
        content = db.DEMO_FILE.read_bytes()
        preview = self.upload(content)
        self.assertEqual(preview.status_code, 200)
        create_app(self.config | {"AUTO_SEED": True})
        self.assertEqual(self.confirm(preview).status_code, 409)
        windows_with_bom = b"\xef\xbb\xbf" + content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertEqual(self.upload(windows_with_bom).status_code, 409)
        self.assertEqual(self.counts(), (40, 9, 0))

    def test_imported_demo_remains_visible_and_prevents_another_seed(self):
        content = db.DEMO_FILE.read_bytes()
        self.assertEqual(self.confirm(self.upload(content)).status_code, 303)
        self.assertEqual(self.upload(b"\xef\xbb\xbf" + content).status_code, 409)
        result = self.app.test_cli_runner().invoke(args=["seed-demo"])
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(self.counts(), (40, 9, 1))
        self.assertIn("237\u202f050,00", self.client.get("/").text)

    def test_html_is_escaped(self):
        self.add("2026-04-01", "<script>не исполняется</script>", "1", comment="<b>Текст</b>")
        for endpoint in ("/", "/operations", "/dynamics"):
            page = self.client.get(endpoint)
            self.assertIn("&lt;script&gt;не исполняется&lt;/script&gt;", page.text)
            self.assertNotIn("<script>не исполняется</script>", page.text)
        self.assertIn("&lt;b&gt;Текст&lt;/b&gt;", self.client.get("/operations").text)


if __name__ == "__main__":
    unittest.main()
