# Detailed CNV Workflow and Deployment Guide

[Project overview](README.md) · [Standalone Django project](../django/)

An Airflow pipeline that takes a GRCh38 alignment, calls copy-number variants (CNVs) with CNVpytor in Singularity, validates the paired TSV and VCF exports, and imports the verified calls into a Django sample registry. Re-running the same analysis can reuse a verified result. An identical HTTP import returns the existing analysis and leaves its call count unchanged.

## Architecture

```mermaid
flowchart LR
    UI[Airflow UI and Execution API] --> Metadata[(Airflow PostgreSQL)]
    DAG[Python DAG] --> Parser[DAG processor]
    Parser --> Metadata
    Metadata --> Scheduler[Scheduler]
    Scheduler --> Executor[CeleryExecutor]
    Executor --> Redis[(Redis broker)]
    Redis --> Worker[Celery worker on Linux]
    Worker --> UI
    Input[GRCh38 FASTA and BAM or FASTQ] --> SIF[Singularity CE and SIFs]
    Worker --> SIF
    SIF --> Output[Verified TSV and VCF on disk]
    Output --> Worker
    Worker -->|Authenticated HTTP| Registry[Django API and pages]
    Registry --> RegistryDB[(Registry PostgreSQL)]
```

Docker Compose runs the Airflow API server, scheduler, DAG processor, triggerer, Redis, and Airflow's PostgreSQL database. The registry runs under Gunicorn with its own PostgreSQL database. One Celery worker runs on the same Linux host and uses the installed Singularity CE runtime. The worker connects to PostgreSQL and Redis through Unix sockets within a private local directory. HTTP traffic between the worker and the two web services uses loopback. This topology was used in the original deployment because nested Singularity required changes to the rootless Docker environment.

| Layer | Tools and versions |
| --- | --- |
| Orchestration | Apache Airflow 3.4.0, TaskFlow, CeleryExecutor, Redis 7.2, PostgreSQL 16 |
| Execution and transport | Singularity CE, Airflow Singularity provider 3.9.5, Airflow HTTP provider 6.3.0, spython 0.3.14 |
| Optional alignment | BWA-MEM 0.7.17, samtools 1.16.1 |
| CNV calling and validation | CNVpytor 1.3.2, pysam 0.23.3, GRCh38 and CNVpytor's bundled GC/mask resources |
| Registry | Django 5.2, PostgreSQL 16, psycopg, Gunicorn, WhiteNoise; SQLite for local tests |
| Development | Python 3.12, uv with separate checked-in lockfiles, Ruff, ty, pytest |

## Inputs, stages, and outputs

### Input contract

- A manifest maps an allowed sample code to the registry project, participant, and sample identifiers. The included manifest lists public Genome in a Bottle (GIAB) reference sample codes. It contains example file paths under the local data root. No sequence data are included.
- In `existing_bam` mode, provide a coordinate-sorted BAM, a matching BAI or CSI, a GRCh38 FASTA, and its `.fai`. Canonical contig names use the `chr` prefix. The pipeline checks that the selected contig lengths match GRCh38 in both the BAM and FASTA.
- In `fastq` mode, provide paired FASTQ files, the indexed GRCh38 FASTA, and a BWA index prefix. The supported DAG parameters are `sample`, `mode`, `scope` (`chr21` or `wgs`), and `bin_size` (a multiple of 100 between 100 and 100,000 bp). The default bin size is 1,000 bp. The `wgs` scope covers chr1–22, chrX and chrY.
- An explicit `legacy_sort_header` manifest flag allows a documented exception for trusted prepared BAMs with a misleading header. It checks indexed reads in bounded windows; file-wide sort order is outside that check. The portfolio manifest uses strict validation by default.

### Pipeline stages

1. **Validate and resolve input.** `validate_config` reads parameters and the manifest. `check_alignment_input` checks the applicable files before branch selection. Missing inputs fail at this stage.
2. **Align or reuse.** In FASTQ mode BWA-MEM streams alignments into `samtools sort`. The wrapper runs `samtools quickcheck` and builds the BAM index. The ready-BAM branch skips `run_aligner`. A valid cached alignment in FASTQ mode can also be reused. `verify_bam` checks the selected output before the next stage.
3. **Call CNVs or reuse.** CNVpytor reads BAM depth (`-rd`), selects hg38 resources (`-rg`), builds binned depth histograms (`-his`), partitions the signal (`-partition`), calls DEL/DUP intervals (`-call`), and exports its native TSV and VCF (`-view`). A bin is a genomic window over which read depth is aggregated. The algorithm can join consecutive bins into a larger interval. A normalized depth below the baseline is typical of a deletion and depth above the baseline is typical of a duplication.
4. **Verify and publish.** The pipeline compares native TSV and VCF calls and normalizes coordinates and fields for downstream use. The normalized TSV uses 1-based inclusive intervals. The VCF records the first affected base in `CNV_START` and the last affected base in `END`, uses an anchor base read from the FASTA, and leaves genotype missing. A valid run with zero calls produces a header-only normalized TSV and VCF. After validation, a lock protects publication of the complete result directory by rename on the same filesystem.
5. **Upload and confirm.** `prepare_upload` writes a JSON envelope with the TSV text and metadata. `TSVUploadOperator` uses the standard `HttpOperator` to POST it. `verify_import` issues a separate GET and verifies the returned analysis ID, key, TSV SHA-256, and count.

After either branching stage, the verifier uses `none_failed_min_one_success`. The selected upstream route must succeed and upstream failures block the verifier. On a valid repeat, `run_cnvpytor` is skipped, `reuse_cnv` succeeds, and verification and Django import still execute. XCom carries small values such as configuration, paths, and import metadata. Data files remain on disk.

### Artifacts and identity

| Artifact | Description |
| --- | --- |
| `aligned.bam` and `aligned.bam.bai` | Outputs of the FASTQ branch, published in `.runtime/results/align/<fingerprint>/`. |
| `raw.tsv` and `raw.vcf` | Untouched CNVpytor exports for comparing native output with normalized calls. |
| `calls.tsv` | Registry import with sample, assembly, chromosome, start, end, type, length, normalized read depth, bin size, and per-call metrics. |
| `calls.vcf` | Normalized structural-variant export with symbolic DEL and DUP alleles and reference-backed anchors. It stays on the worker filesystem. |
| `manifest.json` | Analysis metadata and identities of published files. The CNV directory is `.runtime/results/cnv/<fingerprint>/`. |
| Django records | `Sample → Job → CNVAnalysis → CNVCall`. Django also stores logical artifact paths and hashes. The UI offers sample selection, chromosome and DEL/DUP filters, pagination, a metric guide and per-call metric details. The retained UI labels are in Russian. |

The analysis fingerprint is SHA-256 over deterministic metadata including sample, assembly, scope, bin size, input identities, reference/index information, the CNVpytor image hash and the wrapper/export code hashes. BAM identity uses its path, size, modification time and header hash. The BAM index and published exports are hashed by content. With the same inputs and settings, a matching manifest and intact, agreeing files permit reuse. Different local input paths can change the fingerprint.

The registry uses a dedicated bearer-authenticated account for `POST /api/v1/cnv/imports/` and `GET /api/v1/cnv/imports/<analysis_key>/`. It validates metadata, sample, intervals, count and the TSV content hash before writing. A single transaction creates the analysis and its calls. The POST returns `201` for a new analysis, `200` for identical replay, and `409` for a conflicting import. The HTML pages use Django session authentication.

## Recorded project results

These are aggregate results from the original coursework deployment. All four analyses used GRCh38, the ready-BAM branch and 1,000 bp bins.

| GIAB sample | Scope | CNV calls recorded in Django |
| --- | --- | ---: |
| HG002 | chr21 | 64 (50 DEL and 14 DUP) |
| HG002 | WGS, canonical nuclear chromosomes | 3,430 |
| HG003 | chr21 | 71 |
| HG004 | chr21 | 62 |

For HG002 chr21, the first manual UI run completed CNVpytor, output verification, upload and the final GET. The recorded acceptance check compared the complete normalized TSV and VCF interval sets and confirmed the 64 database calls. A second manual run skipped CNVpytor, revalidated the result, completed upload and the final GET, and retained the same Django analysis ID and call count. The original Singularity smoke DAG checked a successful mounted write, an explicit exit status of 7 and a task timeout. Separate negative runs failed on a missing BAM or FASTQ. A Django PostgreSQL run recorded 58 passing tests, including the concurrent replay case.

The original chr21 pilot recorded 1 min 55.23 s and 213,636 KiB MaxRSS for the read-depth step. Peak memory for the worker cgroup in that pilot was approximately 438 MiB. The WGS run completed with an 8 GiB worker limit. The chr21 measurements describe the original pilot and provide no WGS peak measurement. Counts are caller outputs from these particular alignments and settings. The project did not measure sensitivity or precision against a truth set. Data from a different GIAB alignment, different coverage or different parameters can produce different counts.

**Portfolio copy verification.** The merged Compose configuration, shell syntax and both uv lockfiles were checked locally. Airflow's test suite passed all 8 tests. Django passed 57 tests on SQLite and skipped its PostgreSQL-only concurrency test. Ruff formatting, lint, ty and Django's migration consistency check passed. The Docker/Singularity stack and original biological runs were not rerun from this export.

## Reproduce the workflow

### 1. Verify the source locally

Use Python 3.12 and `uv` from the `bioinformatics-engineering/airflow/` project directory. These checks use small generated fixtures. They do not download genetic data, require Docker, or run Singularity.

```sh
uv sync --locked --python 3.12
uv run ruff format --check dags src tests scripts
uv run ruff check dags src tests scripts
uv run ty check dags src tests scripts
uv run pytest -q

(
  cd django_registry
  uv sync --locked --python 3.12
  uv run ruff format --check
  uv run ruff check
  uv run ty check
  uv run pytest -q -rs
  uv run python manage.py makemigrations --check --dry-run
)
```

The Airflow tests cover graph serialization and branch joins, manifest validation, missing input, reference lengths, explicit BAM indexes, legacy BAM handling, TSV/VCF normalization, reusable artifacts, and HTTP response validation. The Django tests cover import atomicity, response codes, authentication, filters and idempotent replay. The concurrent writer test runs when PostgreSQL is configured.

### 2. Prepare a Linux host

For end-to-end execution, use a Linux machine or a Linux VM running Docker Engine, Docker Compose v2.24.4 or newer (for `!override`), Buildx, Python 3.12, uv, Singularity CE, and GNU core utilities, and a non-root user able to run Docker and Singularity. Run Docker and Singularity on the same host as the worker for the Unix sockets and path mounts. Keep the checkout in a short, space-free path for Unix socket and bind-mount paths. Allocate disk space for the reference, alignments, Docker/SIF builds, and outputs. A single chr21 run is the shorter way to exercise the full workflow on genomic input.

Run these commands from the `bioinformatics-engineering/airflow/` project directory in a Bash-compatible shell. The bootstrap creates directories and a mode-0600 `.env` with random credentials. Keep that file local.

```sh
python3 scripts/init_local_env.py
export HW12_HOST_PROJECT="$(pwd -P)"

dc() {
  docker compose -f compose.upstream.yaml -f compose.override.yaml \
    -f compose.host-worker.yaml "$@"
}

dc config -q
dc build airflow-apiserver registry
dc up -d --wait postgres redis registry-db
```

`.env` sets the Airflow and Django web ports, defaulting to 49380 and 49381. Change them locally if they are occupied. The default data root is `data/` under the checkout. For an external data directory, export `HW12_DATA_ROOT` as its canonical absolute path before running Compose or the host worker. The manifest may use paths relative to this directory or absolute paths within it. Choose a data root that contains both the reference and the alignments.

### 3. Initialize the registry and start the web services

```sh
dc run --rm --no-deps registry /app/.venv/bin/python manage.py migrate --noinput
dc run --rm --no-deps registry /app/.venv/bin/python manage.py setup_cnv_import
dc run --rm --no-deps registry /app/.venv/bin/python manage.py createsuperuser

dc run --rm --no-deps -T registry /app/.venv/bin/python manage.py shell -i python <<'PY'
import json
from pathlib import Path
from django.db import transaction
from registry.models import Participant, Project, Sample

manifest = json.loads(Path("/app/samples.json").read_text())
with transaction.atomic():
    for item in manifest["samples"].values():
        project, _ = Project.objects.get_or_create(
            code=item["project_code"], defaults={"name": "GIAB CNV"}
        )
        participant, _ = Participant.objects.get_or_create(
            project=project, code=item["participant_code"]
        )
        Sample.objects.get_or_create(participant=participant, code=item["sample_code"])
PY

dc up -d --no-build airflow-apiserver airflow-dag-processor \
  airflow-scheduler airflow-triggerer registry
dc ps -a
```

The seed step creates the sample identities required by the import API. Edit the manifest before seeding if you use different sample identifiers. The Airflow init service migrates the metadata database and initializes the UI user. After the services are ready, set the compute pool and check for import errors.

```sh
dc exec airflow-scheduler airflow pools set bioinformatics 1 "One bioinformatics task"
dc exec airflow-scheduler airflow dags list-import-errors -o json
```

### 4. Build the SIFs and start the worker

The definitions pin the caller and aligner versions. The CNVpytor recipe fetches its data resources at build time from a pinned upstream revision and checks their SHA-256 values. The build script generates a temporary Dockerfile, exports the resulting Docker image, and converts it to a SIF with Singularity. The input data and scripts are mounted read-only for execution.

```sh
bash scripts/build_sif.sh cnvpytor
bash scripts/build_sif.sh aligner  # Required only for FASTQ mode
singularity build .runtime/images/smoke.sif docker://alpine:3.21

uv venv --python 3.12 .runtime/host-venv
curl -fsSLo .runtime/constraints-3.12.txt \
  https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt
uv pip install --python .runtime/host-venv/bin/python \
  --constraint .runtime/constraints-3.12.txt \
  'apache-airflow[celery,postgres]==3.4.0' \
  'apache-airflow-providers-http==6.3.0' \
  'apache-airflow-providers-singularity==3.9.5' 'spython==0.3.14' 'pysam==0.23.3'

bash scripts/start_host_worker.sh
```

Leave the worker running in that terminal. On a systemd user session, the original one-worker deployment used `MemoryMax=8G`, `CPUQuota=200%` and `TasksMax=256`. The included worker starts with concurrency 1; the foreground command uses the host's default process limits. The default build uses Docker's standard network. Hosts that require BuildKit host networking for the SIF build can explicitly set `HW12_BUILD_NETWORK=host`.

Open [Airflow](http://127.0.0.1:49380/) as `airflow` using the generated password in `.env`. The [Django CNV list](http://127.0.0.1:49381/cnv/) uses the registry account you created above. The smoke DAG `hw12_singularity_smoke` can be unpaused and triggered with `case=success` before supplying any genomic input. Its `verify_marker` task checks a file written through a real Singularity bind mount.

### 5. Supply GRCh38 inputs and trigger the analysis

Obtain a matching reference and alignment for an allowed sample, such as a public alignment listed in the [GIAB data indexes](https://github.com/genome-in-a-bottle/giab_data_indexes). NIST also catalogues [GIAB reference data](https://www.nist.gov/programs-projects/genome-bottle) and [reference FASTA releases](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/references/). Select an alignment produced against the GRCh38 FASTA you will use. For example, an uncompressed reference at `data/reference/genome.fa` and a sorted BAM at `data/bam/HG002.GRCh38.60x.1.bam` match the checked-in manifest. The filename is an example path and does not determine coverage. Change the manifest to match your local filenames as needed.

With samtools installed, create the indexes if absent. For an existing index, keep the correct manifest path and verify it belongs to the exact BAM. For an unsorted input, use `samtools sort` first.

```sh
samtools faidx data/reference/genome.fa
samtools quickcheck -v data/bam/HG002.GRCh38.60x.1.bam
samtools index data/bam/HG002.GRCh38.60x.1.bam
```

In Airflow, unpause `hw12_cnv_pipeline` and trigger with the following parameters.

```json
{
  "sample": "HG002",
  "mode": "existing_bam",
  "scope": "chr21",
  "bin_size": 1000
}
```

In Graph or Grid, confirm that `run_aligner` is skipped, `verify_bam` succeeds, `run_cnvpytor` produces a result, and `verify_cnv_outputs`, `upload_cnv` and `verify_import` succeed. Open the corresponding analysis in Django and compare its ID, displayed count and TSV hash with the verified import. Repeat with identical parameters and check that `run_cnvpytor` is skipped, `reuse_cnv` succeeds, and the final task confirms the same Django analysis. A full `wgs` run starts a separate analysis and takes longer.

For the optional FASTQ route, build the aligner SIF and create a compatible index, for example `bwa index data/reference/genome.fa`. Set `r1` and `r2` on the sample entry to the paired FASTQ paths and `bwa_index` to the prefix (`reference/genome.fa` in this example). Trigger with `mode=fastq`. The direct original biological runs used existing BAMs. The FASTQ path is implemented, with branch and missing-input checks exercised on fixtures.

For a separate registry test run against PostgreSQL, leave `registry-db` running and use the test settings below. Django creates a separate test database. Stop the worker process and use `dc down` when finished. Named PostgreSQL volumes persist under the normal `down` command.

```sh
dc run --rm --no-deps -T -e REGISTRY_PRODUCTION=0 registry \
  /app/.venv/bin/python -m pytest -q -rs
```

## Repository map

| Path | Contents |
| --- | --- |
| [dags/](dags/) | Main CNV DAG and opt-in Singularity smoke DAG. |
| [src/hw12_pipeline/](src/hw12_pipeline/) | Manifest loading, input and artifact validation, native export normalization, and staged Singularity/TSV upload operators. |
| [containers/](containers/) and [scripts/](scripts/) | SIF recipes and build/runtime scripts for the aligner, caller, smoke test and host worker, plus the local environment bootstrap. |
| [compose.upstream.yaml](compose.upstream.yaml), [compose.override.yaml](compose.override.yaml), [compose.host-worker.yaml](compose.host-worker.yaml) | Adapted upstream Airflow base, project image and web services, and host-worker sockets. |
| [Dockerfile](Dockerfile), [Dockerfile.registry](Dockerfile.registry), [.env.example](.env.example) | Airflow image extension, Django image, and empty local credential template. |
| [manifests/samples.json](manifests/samples.json) | Public sample identifiers and configurable local input paths. |
| [django_registry/](django_registry/) | Django settings, models, migrations, import and UI code, templates, CSS, management commands, and tests. |
| [tests/test_pipeline.py](tests/test_pipeline.py), [pyproject.toml](pyproject.toml), [uv.lock](uv.lock) | Airflow regression tests, dependency definitions, and the Airflow Python lockfile. Django has its own dependency definition and lockfile. |

The portfolio adaptation replaces deployment-specific paths and connections with a local data root, loopback bindings and generated credentials. It uses a fresh registry seeded from the public sample identifiers. The package carries no source FASTQ/BAM, individual call exports, intermediate .pytor data, database dumps, private logs, or credentials.

The base Compose file is adapted from [Apache Airflow 3.4.0](https://airflow.apache.org/docs/apache-airflow/3.4.0/howto/docker-compose/index.html). Its attribution, [Apache license](third_party/apache-airflow-LICENSE.txt) and [notice](third_party/apache-airflow-NOTICE.txt) are included. CNVpytor terminology and file formats are described in the [CNVpytor project](https://github.com/abyzovlab/CNVpytor) and its [documentation](https://abyzovlab.github.io/CNVpytor-course/data-import.html).
