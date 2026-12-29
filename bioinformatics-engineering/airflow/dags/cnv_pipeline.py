"""Align or reuse a BAM, call CNV in a SIF, and upload the verified TSV."""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from airflow.providers.http.hooks.http import HttpHook
from airflow.sdk import Param, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowException
from airflow.task.trigger_rule import TriggerRule

from hw12_pipeline import artifacts, config
from hw12_pipeline.operators import (
    CONNECTION_ID,
    HTTP_OPTIONS,
    StagedSingularityOperator,
    TSVUploadOperator,
    check_import_response,
)

LOGGER = logging.getLogger(__name__)
CONTAINER_VOLUMES = [
    f"{config.DATA_ROOT}:{config.DATA_ROOT}:ro",
    f"{config.SCRIPTS}:{config.SCRIPTS}:ro",
    f"{config.RESULTS}:{config.RESULTS}:rw",
]


def stage_for(task_id: str) -> Path | None:
    path = get_current_context()["ti"].xcom_pull(task_ids=task_id, key="stage_directory")
    return Path(path) if path else None


@dag(
    dag_id="hw12_cnv_pipeline",
    description="GRCh38 → CNVpytor TSV/VCF → Django registry",
    start_date=datetime(2026, 12, 6, tzinfo=UTC),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={
        "sample": Param("HG002", type="string"),
        "mode": Param("existing_bam", enum=["existing_bam", "fastq"]),
        "scope": Param("wgs", enum=list(config.SCOPE_CHROMS)),
        "bin_size": Param(1000, type="integer", minimum=100, maximum=100000, multipleOf=100),
    },
    tags=["hw12", "cnv"],
)
def cnv_pipeline():
    @task
    def validate_config() -> dict:
        params = get_current_context()["params"]
        return config.load_sample(
            params["sample"], params["mode"], params["scope"], params["bin_size"], config.MANIFEST
        )

    @task
    def check_alignment_input(run: dict) -> dict:
        return artifacts.alignment_config(run)

    @task.branch
    def choose_alignment_path(run: dict) -> str:
        if run["mode"] == "existing_bam" or artifacts.reusable(
            Path(run["alignment_directory"]), run["alignment_fingerprint"], artifacts.BAM_FILES
        ):
            return "reuse_bam"
        return "alignment_command"

    @task
    def alignment_command(run: dict) -> str:
        return repr(
            [
                "bash",
                str(config.SCRIPTS / "run_aligner.sh"),
                run["reference"],
                run["bwa_index"],
                run["sample_code"],
                run["r1"],
                run["r2"],
            ]
        )

    @task
    def reuse_bam(run: dict) -> None:
        LOGGER.info("Reusing validated or cached BAM for %s", run["sample_code"])

    @task(trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS)
    def verify_bam(run: dict) -> dict:
        return artifacts.verify_alignment(run, stage_for("run_aligner"))

    @task
    def check_cnv_input(run: dict) -> dict:
        return artifacts.cnv_config(run)

    @task.branch
    def choose_cnv_path(run: dict) -> str:
        return (
            "reuse_cnv"
            if artifacts.reusable(
                Path(run["cnv_directory"]),
                run["metadata"]["fingerprint"],
                artifacts.CNV_FILES,
                run["metadata"],
            )
            else "cnvpytor_command"
        )

    @task
    def cnvpytor_command(run: dict) -> str:
        return repr(
            [
                "bash",
                str(config.SCRIPTS / "run_cnvpytor.sh"),
                run["bam"],
                run["bai"],
                str(run["bin_size"]),
                *run["chromosomes"],
            ]
        )

    @task
    def reuse_cnv(run: dict) -> None:
        LOGGER.info("Reusing CNV analysis %s", run["metadata"]["analysis_key"])

    @task(trigger_rule=TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS)
    def verify_cnv_outputs(run: dict) -> dict:
        return artifacts.verify_cnv(run, stage_for("run_cnvpytor"), get_current_context()["run_id"])

    @task
    def prepare_upload(result: dict) -> str:
        request_dir = config.RESULTS / ".requests"
        request_dir.mkdir(parents=True, exist_ok=True)
        tsv = (Path(result["directory"]) / "calls.tsv").read_bytes().decode("utf-8")
        metadata = {k: v for k, v in result["metadata"].items() if k != "producer_run_id"}
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=request_dir, suffix=".json", delete=False
        ) as target:
            json.dump({"tsv": tsv, "metadata": metadata}, target, ensure_ascii=True)
        request_key = config.digest_json(
            [get_current_context()["run_id"], metadata["analysis_key"]]
        )
        final_path = request_dir / f"{request_key}.json"
        Path(target.name).replace(final_path)
        return str(final_path)

    @task(retries=1, retry_delay=timedelta(seconds=30))
    def verify_import(result: dict, posted: dict) -> None:
        metadata = result["metadata"]
        response = HttpHook(method="GET", http_conn_id=CONNECTION_ID).run(
            f"api/v1/cnv/imports/{metadata['analysis_key']}/", extra_options=HTTP_OPTIONS
        )
        if response.status_code != 200:
            raise AirflowException(f"CNV import verification received HTTP {response.status_code}")
        verified = check_import_response(response, metadata)
        if verified["analysis_id"] != posted["analysis_id"]:
            raise AirflowException("Django GET returns a different analysis from POST")
        LOGGER.info(
            "Verified CNV analysis %s, %d calls", verified["analysis_id"], verified["record_count"]
        )

    # TaskFlow resolves XComArg into the annotated type when each task executes.
    run = check_alignment_input(validate_config())  # ty: ignore[invalid-argument-type]
    alignment_choice = choose_alignment_path(run)  # ty: ignore[invalid-argument-type]
    align_args = alignment_command(run)  # ty: ignore[invalid-argument-type]
    align = StagedSingularityOperator(
        task_id="run_aligner",
        image=str(config.IMAGES / config.ALIGNER_IMAGE),
        command=str(align_args),
        volumes=CONTAINER_VOLUMES,
        pool="bioinformatics",
        execution_timeout=timedelta(hours=12),
    )
    cached_bam = reuse_bam(run)  # ty: ignore[invalid-argument-type]
    bam = verify_bam(run)  # ty: ignore[invalid-argument-type]
    alignment_choice >> [align_args, cached_bam]
    align_args >> align >> bam
    cached_bam >> bam

    analysis = check_cnv_input(bam)  # ty: ignore[invalid-argument-type]
    cnv_choice = choose_cnv_path(analysis)  # ty: ignore[invalid-argument-type]
    caller_args = cnvpytor_command(analysis)  # ty: ignore[invalid-argument-type]
    caller = StagedSingularityOperator(
        task_id="run_cnvpytor",
        image=str(config.IMAGES / config.CNV_IMAGE),
        command=str(caller_args),
        volumes=CONTAINER_VOLUMES,
        pool="bioinformatics",
        execution_timeout=timedelta(hours=12),
    )
    cached_cnv = reuse_cnv(analysis)  # ty: ignore[invalid-argument-type]
    result = verify_cnv_outputs(analysis)  # ty: ignore[invalid-argument-type]
    cnv_choice >> [caller_args, cached_cnv]
    caller_args >> caller >> result
    cached_cnv >> result

    payload = prepare_upload(result)  # ty: ignore[invalid-argument-type]
    upload = TSVUploadOperator(
        task_id="upload_cnv",
        http_conn_id=CONNECTION_ID,
        endpoint="api/v1/cnv/imports/",
        data=str(payload),
        headers={"Content-Type": "application/json"},
        method="POST",
        deferrable=False,
        log_response=False,
        extra_options=HTTP_OPTIONS,
        retries=2,
        retry_delay=timedelta(seconds=30),
        retry_exponential_backoff=True,
    )
    payload >> upload
    verify_import(result, upload.output)  # ty: ignore[invalid-argument-type]


pipeline = cnv_pipeline()
