"""Airflow entry point for the local Spark load and dimensional SQL export."""

import os
from datetime import UTC, datetime
from pathlib import Path

from airflow.decorators import dag, task
from airflow.models.param import Param
from airflow.operators.python import get_current_context

LAB_DIR = Path(__file__).resolve().parent
BATCHES = ("first", "late")


def run_dir() -> Path:
    return Path(os.environ.get("DATA_ENGINEERING_RUN_DIR", LAB_DIR / ".runtime")).resolve()


@dag(
    dag_id="billing_crm_local",
    start_date=datetime(2025, 1, 1, tzinfo=UTC),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={"batch": Param("first", type="string", enum=list(BATCHES))},
    tags=["synthetic", "data-engineering"],
)
def billing_crm_local():
    @task
    def load_events() -> dict[str, int]:
        from pipeline import load_batch

        batch = get_current_context()["params"]["batch"]
        if batch not in BATCHES:
            raise ValueError(f"Unknown fixture batch: {batch!r}")
        return load_batch(LAB_DIR / "fixtures" / f"{batch}.jsonl", run_dir() / "warehouse.sqlite")

    @task
    def publish_csv() -> None:
        from pipeline import export_bi

        directory = run_dir()
        export_bi(directory / "warehouse.sqlite", directory / "daily_account_metrics.csv")

    load_events() >> publish_csv()


billing_crm_dag = billing_crm_local()
