"""Regression examples for querying the warehouse and running its Airflow DAG."""

import csv
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pipeline import export_bi, load_batch, spark_session

LAB = Path(__file__).resolve().parent
FIRST = LAB / "fixtures" / "first.jsonl"
LATE = LAB / "fixtures" / "late.jsonl"
FIELDS = (
    "event_date",
    "account_id",
    "paid_invoice_count",
    "paid_amount_cents",
    "leads_created",
    "leads_qualified",
)
BASELINE = [
    ("2025-01-02", "acct-1", 1, 1200, 1, 0),
    ("2025-01-03", "acct-1", 0, 0, 0, 1),
]
RESTATED = [
    ("2025-01-02", "acct-1", 2, 2000, 1, 1),
    ("2025-01-03", "acct-1", 0, 0, 0, 1),
]


def metrics(warehouse):
    with closing(sqlite3.connect(warehouse)) as db:
        return db.execute(
            "SELECT event_date, account_id, paid_invoice_count, paid_amount_cents,"
            " leads_created, leads_qualified FROM bi_daily_account ORDER BY event_date, account_id"
        ).fetchall()


class WarehouseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = cls.enterClassContext(spark_session())

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.warehouse = self.directory / "warehouse.sqlite"
        self.destination = self.directory / "daily_account_metrics.csv"

    def load(self, batch):
        return load_batch(batch, self.warehouse, spark=self.spark)

    def write_batch(self, *rows):
        batch = self.directory / "batch.jsonl"
        batch.write_text(
            "".join((row if isinstance(row, str) else json.dumps(row)) + "\n" for row in rows),
            encoding="utf-8",
        )
        return batch

    def assert_fact_count(self, expected):
        with closing(sqlite3.connect(self.warehouse)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fact_event").fetchone(), (expected,))

    def test_incremental_late_arrivals_and_portable_snapshot(self):
        self.assertEqual(self.load(FIRST), {"inserted": 3, "replayed": 0})
        self.assertEqual(metrics(self.warehouse), BASELINE)
        self.assertEqual(self.load(LATE), {"inserted": 2, "replayed": 0})
        self.assertEqual(metrics(self.warehouse), RESTATED)
        export_bi(self.warehouse, self.destination)
        snapshot = self.destination.read_bytes()
        with self.destination.open(encoding="utf-8", newline="") as csv_file:
            self.assertEqual(
                list(csv.reader(csv_file)),
                [list(FIELDS), *[list(map(str, row)) for row in RESTATED]],
            )

        self.assertEqual(self.load(LATE), {"inserted": 0, "replayed": 2})
        self.assert_fact_count(5)
        export_bi(self.warehouse, self.destination)
        self.assertEqual(self.destination.read_bytes(), snapshot)

    def test_strict_schema_and_conflicts_reject_the_whole_batch(self):
        self.load(FIRST)
        original = json.loads(FIRST.read_text(encoding="utf-8").splitlines()[0])
        new = original | {"event_id": "new-invoice"}
        for label, rows in [
            ("malformed JSON", [new, "{"]),
            ("unknown column", [new, new | {"unknown": False}]),
            ("wrong type", [new, new | {"amount_cents": "1200"}]),
            ("impossible calendar date", [new, new | {"occurred_at": "2025-02-30T00:00:00Z"}]),
            ("conflicting stored key", [new, original | {"amount_cents": 999}]),
            ("conflicting incoming key", [new, new | {"amount_cents": 999}]),
        ]:
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    self.load(self.write_batch(*rows))
                self.assert_fact_count(3)
                self.assertEqual(metrics(self.warehouse), BASELINE)

    def test_event_identity_is_source_scoped_and_counts_in_batch_replays(self):
        self.load(FIRST)
        shared_id = {
            "source": "crm",
            "event_id": "invoice-1",
            "account_id": "acct-1",
            "occurred_at": "2025-01-02T12:00:00Z",
            "event_type": "lead_created",
            "amount_cents": None,
        }
        self.assertEqual(
            self.load(self.write_batch(shared_id, shared_id)),
            {
                "inserted": 1,
                "replayed": 1,
            },
        )
        self.assert_fact_count(4)
        self.assertEqual(metrics(self.warehouse)[0], ("2025-01-02", "acct-1", 1, 1200, 2, 0))


class AirflowTests(unittest.TestCase):
    def test_manual_run_loads_sql_and_exports_csv(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        airflow_home = directory / "airflow"
        env = os.environ | {
            "AIRFLOW_HOME": str(airflow_home),
            "AIRFLOW__CORE__DAGS_FOLDER": str(LAB),
            "AIRFLOW__CORE__LOAD_EXAMPLES": "False",
            "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN": f"sqlite:///{airflow_home / 'airflow.db'}",
            "AIRFLOW__CORE__EXECUTOR": "SequentialExecutor",
            "DATA_ENGINEERING_RUN_DIR": str(directory / "output"),
        }

        def airflow(*args):
            result = subprocess.run(
                [sys.executable, "-m", "airflow", *args],
                cwd=LAB,
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        airflow("db", "migrate")
        airflow(
            "dags",
            "test",
            "billing_crm_local",
            "2025-01-01T00:00:00+00:00",
            "--conf",
            '{"batch":"late"}',
        )
        output = directory / "output"
        self.assertEqual(
            metrics(output / "warehouse.sqlite"), [("2025-01-02", "acct-1", 1, 800, 0, 1)]
        )
        with (output / "daily_account_metrics.csv").open(encoding="utf-8", newline="") as csv_file:
            self.assertEqual(
                list(csv.reader(csv_file)),
                [list(FIELDS), ["2025-01-02", "acct-1", "1", "800", "0", "1"]],
            )
        with closing(sqlite3.connect(airflow_home / "airflow.db")) as db:
            self.assertEqual(
                db.execute(
                    "SELECT task_id, state FROM task_instance WHERE dag_id = ? ORDER BY task_id",
                    ("billing_crm_local",),
                ).fetchall(),
                [("load_events", "success"), ("publish_csv", "success")],
            )


if __name__ == "__main__":
    unittest.main()
