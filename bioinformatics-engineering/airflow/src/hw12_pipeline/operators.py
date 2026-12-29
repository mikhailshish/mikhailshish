"""Small adapters around the two upstream Airflow providers."""

import json
from pathlib import Path
from tempfile import mkdtemp

from airflow.providers.http.operators.http import HttpOperator
from airflow.providers.singularity.operators.singularity import SingularityOperator
from airflow.sdk import Context
from airflow.sdk.exceptions import AirflowException, AirflowFailException
from requests import Response

from . import config

HTTP_OPTIONS = {"timeout": (5, 60), "allow_redirects": False, "check_response": False}
CONNECTION_ID = "django_registry"


class StagedSingularityOperator(SingularityOperator):
    """Use a new private output directory on every task attempt."""

    def execute(self, context: Context) -> None:
        staging = config.RESULTS / ".staging"
        staging.mkdir(parents=True, exist_ok=True)
        stage = mkdtemp(prefix=f"{self.task_id}-", dir=staging)
        arguments = self._get_command()
        if not isinstance(arguments, list) or len(arguments) < 2:
            raise AirflowFailException("A staged Singularity command needs a list of arguments")
        self.command = repr([*arguments[:2], stage, *arguments[2:]])
        self.options = config.runtime_options()
        self.log.info("Attempt directory: %s", stage)
        try:
            super().execute(context)
        except BaseException:
            # The pinned provider's execute has no finally block around the instance.
            if self.instance is not None:
                try:
                    self.instance.stop()
                except Exception:
                    self.log.debug("Instance already stopped or cleanup failed", exc_info=True)
            raise
        context["ti"].xcom_push(key="stage_directory", value=stage)


class TSVUploadOperator(HttpOperator):
    """Read the request body after templating its path and let HttpOperator send it."""

    def execute(self, context: Context) -> dict:
        path = self.data
        if not isinstance(path, str):
            raise AirflowFailException("Upload request path must be a string")
        self.data = Path(path).read_text(encoding="utf-8")
        try:
            return super().execute(context)
        finally:
            self.data = path

    def process_response(self, context: Context, response: Response | list[Response]) -> dict:
        if isinstance(response, list):
            raise AirflowFailException("Expected a single Django import response")
        if response.status_code in {408, 429} or response.status_code >= 500:
            raise AirflowException(f"Temporary Django import error: HTTP {response.status_code}")
        if response.status_code not in {200, 201}:
            raise AirflowFailException(f"Django rejected CNV import: HTTP {response.status_code}")
        if not isinstance(self.data, str):
            raise AirflowFailException("Expected a serialized CNV import request")
        message = json.loads(self.data)["metadata"]
        return check_import_response(response, message)


def check_import_response(response: Response, metadata: dict) -> dict:
    try:
        body = response.json()
    except ValueError as error:
        raise AirflowFailException("Django did not return JSON") from error
    keys = ("analysis_key", "tsv_sha256", "record_count")
    if (
        not isinstance(body, dict)
        or any(body.get(key) != metadata[key] for key in keys)
        or type(body.get("record_count")) is not int
        or type(body.get("created")) is not bool
        or body["created"] != (response.status_code == 201)
        or type(body.get("analysis_id")) is not int
        or body["analysis_id"] < 1
        or body.get("url") != f"/cnv/{body['analysis_id']}/"
    ):
        raise AirflowFailException("Django response does not match the published CNV analysis")
    return {key: body[key] for key in (*keys, "analysis_id", "created", "url")}
