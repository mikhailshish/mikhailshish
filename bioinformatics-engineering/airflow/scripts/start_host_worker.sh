#!/usr/bin/env bash
# Run on the Linux host after launching the stack with compose.host-worker.yaml.
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$project"

set -a
source .env
set +a

export PYTHONPATH="$project/src"
export AIRFLOW_HOME="$project/.runtime/host-airflow"
export AIRFLOW__CORE__EXECUTOR=CeleryExecutor
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DAGS_FOLDER="$project/dags"
export AIRFLOW__CORE__FERNET_KEY="$FERNET_KEY"
export AIRFLOW__CORE__EXECUTION_API_SERVER_URL="http://127.0.0.1:$AIRFLOW_WEB_PORT/execution/"
export AIRFLOW__DATABASE__SQL_ALCHEMY_CONN="postgresql+psycopg://airflow:$AIRFLOW_DB_PASSWORD@/airflow?host=$project/.runtime/sockets/postgres"
export AIRFLOW__CELERY__RESULT_BACKEND="db+$AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"
export AIRFLOW__CELERY__BROKER_URL="redis+socket://$project/.runtime/sockets/redis/redis.sock?virtual_host=0"
export AIRFLOW__CELERY__WORKER_CONCURRENCY=1
export AIRFLOW__LOGGING__BASE_LOG_FOLDER="$project/logs"
export HW12_DATA_ROOT="${HW12_DATA_ROOT:-$project/data}"
export HW12_RESULTS="$project/.runtime/results"
export HW12_IMAGES="$project/.runtime/images"
export HW12_SCRIPTS="$project/scripts"
export HW12_MANIFEST="$project/manifests/samples.json"
export HW12_SINGULARITY_OPTIONS="${HW12_SINGULARITY_OPTIONS:-[]}"
export AIRFLOW_CONN_DJANGO_REGISTRY
AIRFLOW_CONN_DJANGO_REGISTRY=$(python3 -c '
import json, os
print(json.dumps({
    "conn_type": "http",
    "host": "http://127.0.0.1",
    "port": int(os.environ["REGISTRY_WEB_PORT"]),
    "extra": {"Authorization": "Bearer " + os.environ["REGISTRY_CNV_IMPORT_TOKEN"]},
}))
')

exec "$project/.runtime/host-venv/bin/airflow" celery worker --concurrency 1 --skip-serve-logs
