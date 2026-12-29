"""Opt-in real-worker probes for Singularity I/O, failure and timeout."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.sdk import Param, dag, get_current_context, task

from hw12_pipeline import config
from hw12_pipeline.operators import StagedSingularityOperator


@dag(
    dag_id="hw12_singularity_smoke",
    schedule=None,
    start_date=datetime(2026, 12, 6, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    params={"case": Param("success", enum=["success", "exit7", "timeout"])},
    tags=["hw12", "smoke"],
)
def singularity_smoke():
    @task
    def command() -> str:
        requested = get_current_context()["params"]["case"]
        return repr(["sh", str(config.SCRIPTS / "smoke.sh"), requested])

    @task
    def verify_marker() -> None:
        path = get_current_context()["ti"].xcom_pull(task_ids="probe", key="stage_directory")
        if not path or (Path(path) / "marker.txt").read_text() != "singularity-ok\n":
            raise ValueError("Missing Singularity bind-mount smoke marker")

    arguments = command()
    probe = StagedSingularityOperator(
        task_id="probe",
        image=str(config.IMAGES / "smoke.sif"),
        command=str(arguments),
        volumes=[f"{config.RESULTS}:{config.RESULTS}:rw", f"{config.SCRIPTS}:{config.SCRIPTS}:ro"],
        pool="bioinformatics",
        execution_timeout=timedelta(seconds=30),
    )
    arguments >> probe >> verify_marker()


smoke = singularity_smoke() if os.environ.get("HW12_ENABLE_SMOKE") == "1" else None
