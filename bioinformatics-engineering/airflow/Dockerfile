FROM apache/airflow:3.4.0-python3.12@sha256:818f94affc5bd7ce0be0cc04f2ace09aa8382e65190a73a08881229ff32700cb

USER airflow
RUN pip install --no-cache-dir "apache-airflow==3.4.0" \
      "apache-airflow-providers-http==6.3.0" \
      "apache-airflow-providers-singularity==3.9.5" \
      "spython==0.3.14" "pysam==0.23.3" \
      --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt \
    && pip check

COPY --chown=airflow:root src/hw12_pipeline /opt/hw12/src/hw12_pipeline
ENV PYTHONPATH=/opt/hw12/src
