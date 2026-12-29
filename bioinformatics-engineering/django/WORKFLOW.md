# Technical workflow: Genomic Sample and Variant Registry

**Mikhail Shishmakov · MIPT · December 2026**

[← Project overview](README.md)

A Django web application for cataloging samples, sequencing libraries and completed variant-calling runs. It imports selected diploid genotypes from indexed VCF and gVCF files, calculates two single-marker traits, and exposes the source record and quality evidence behind each result.

This portfolio snapshot comes from a bioinformatics coursework project. The primary workflow is the Django registry from Homework 11. The source also contains the Django-side copy-number variant (CNV) importer added during the subsequent assignment. The original interface and source comments retain their language.

## What the application does

- Register projects, participants, samples, sequencing libraries, pipeline versions, pipeline steps, runs and output-file metadata.
- Import a limited set of non-reference biallelic SNP genotypes from a completed run. Look up the two marker positions independently of the general selection limit.
- Store versioned trait predictions with their genomic coordinates, evidence source, genotype and quality measures. Record an explicit unknown result when the evidence is missing, ambiguous or below the configured thresholds.
- Display a dashboard, searchable and paginated sample list, sample and run detail pages, and two charts. The dashboard can filter predictions by trait. A contig filter on the run page changes its genotype table while retaining the whole-run chart and both prediction cards.
- Use Django sessions, group permissions and CSRF-protected forms. Users with edit permission can update a sample description. Staff can manage the registered reference entities through Django admin.

The web application consumes existing output files. Variant calling was performed upstream using DeepVariant WGS 1.10.0 against GRCh38.

## Architecture

```text
Browser → Django URLs → permission checks → views/forms → HTML templates + CSS
                                              ↓
                                Django ORM → PostgreSQL or SQLite

Management commands → artifact and header validation → indexed pysam reads
                          → genotype selection / trait rules → Django ORM
```

Django serves HTML directly. GET queries drive filters and charts. Native HTML disclosure elements expose prediction evidence. WhiteNoise serves collected static assets in production mode. The verified coursework deployment ran Django behind Gunicorn and connected to PostgreSQL on loopback.

### Repository map

| Path | Responsibility |
| --- | --- |
| [config/](config/) | Settings, root URL configuration and WSGI entry point. |
| [registry/models.py](registry/models.py) and [registry/migrations/](registry/migrations/) | Relational schema, uniqueness, model validation and schema history. |
| [registry/ingest.py](registry/ingest.py) | Manifest validation, artifact metadata, transactional import and replay checks. |
| [registry/variants.py](registry/variants.py) | Indexed reads, contig normalization, SNP selection and evidence validation. |
| [registry/traits.py](registry/traits.py) and [registry/predictions.py](registry/predictions.py) | Marker definitions, deterministic rules and persistence of versioned predictions. |
| [registry/management/commands/](registry/management/commands/) | Django CLI for variant import, prediction and role setup, plus configuration of the optional CNV service account. |
| [registry/views.py](registry/views.py), [registry/forms.py](registry/forms.py), [templates](registry/templates/registry/) and [CSS](registry/static/registry/site.css) | Authenticated dashboard, sample and run pages, filters and description editing. |
| [tests/](tests/) | Unit and workflow tests with synthetic indexed genomic input files and Django's test client. |
| [scripts/make_demo_inputs.py](scripts/make_demo_inputs.py) | Portfolio-specific generator for a standalone demonstration dataset and manifest. |
| [pyproject.toml](pyproject.toml), [uv.lock](uv.lock), [.python-version](.python-version) | Dependency bounds, exact resolved packages, test configuration and Python selection. |

### Data model

A project has participants, a participant has samples, and a sample has sequencing libraries with input-file records. A pipeline has a name, version and ordered steps. Each run belongs to one sample and one pipeline version. An explicit join model connects a run to any libraries from that sample. Run artifacts store a path, role and identity.

A genomic coordinate is unique by assembly, contig and 1-based position. A genotype references the run, sample, coordinate and two alleles. Uniqueness prevents two genotype rows for the same run and coordinate. A prediction links a run and a trait to its coordinate, rule version, outcome, optional source artifact and structured evidence. A given run, trait and rule version identify a single prediction.

## Inputs and outputs

| Input | Requirements and use |
| --- | --- |
| JSON manifest | GRCh38 assembly, reference path, project code and name, pipeline name and version, and a list of runs with unique keys. Each run names its participant, sample and indexed variant files. Libraries, QC and notes are optional. |
| One VCF and one gVCF per run | Both headers must name exactly the manifest sample. Supply absolute file paths. Each stream needs a single adjacent TBI/CSI index or an explicit index path in the manifest. |
| Indexed FASTA | Supplies the expected reference allele and the first base of any gVCF block. Its target contig lengths must agree with the GRCh38 lengths checked by the importer. The FASTA needs an FAI and a compressed FASTA also needs a GZI. |
| Optional input-file metadata | The manifest can attach files such as a BAM and BAI to a library. The registry validates their paths and records them for provenance. |

Outputs are database records for runs, artifacts, the selected genotype subset and trait predictions. The Django CLI reports counts of newly created and existing records. The browser presents the same saved evidence along with sample, project and pipeline context.

## Import and prediction algorithms

1. **Validate and open artifacts.** Check the manifest, exact sample identity, index availability and target chromosomal lengths. Normalize recognized chromosome aliases and reject ambiguous names. Track artifact identity using file-system metadata before and after reading.
2. **Select genotypes.** Scan VCF records in file order. Keep up to 200 unambiguous `PASS` biallelic SNPs with complete diploid, non-reference genotypes. Independently retrieve both marker positions and add valid non-reference marker genotypes outside the general selection. Store the subset under a transaction per run.
3. **Resolve marker evidence.** Verify the target REF against FASTA. Query the indexed VCF for the target. When there is no overlapping VCF record, query the gVCF. A reference block must cover the marker through its inclusive `END`, support `0/0`, and have a REF base that matches FASTA at the block start. The target's own reference base comes from its own FASTA position.
4. **Apply the rule.** Database and VCF positions are 1-based. The single-position query for `POS` uses the 0-based half-open interval `[POS - 1, POS)`. Marker evidence must have genotype quality `GQ ≥ 20` and depth `≥ 8`. A gVCF block prefers `MIN_DP` when present. A valid genotype is interpreted by counting alternative alleles and indexing the marker's three outcomes.
5. **Save and verify.** Store the prediction with its rule version and evidence. A confirmed `0/0` is represented in the evidence. Repeating the same import and prediction reuses the saved records. Changed artifacts under an existing run key raise a conflict. The dry run performs the storage checks and rolls back each transaction.

| GRCh38 marker | Rule used by the registry |
| --- | --- |
| ABCC11 rs17822931, `chr16:48224287 C>T` | `C/C` or `C/T` gives wet earwax type. `T/T` gives dry earwax type. |
| MCM6/LCT rs4988235, `chr2:135851076 G>A` | `G/A` or `A/A` indicates a lactase-persistence marker. `G/G` indicates lower activity under this single-marker model. |

The lactase association is population dependent. Outcomes are educational marker interpretations. The charts report counts of saved outcomes for the selected runs.

## Verified coursework results

The following totals refer to the original three completed whole-genome runs and the initial Django workflow. They were recorded during PostgreSQL and browser acceptance.

| Measurement | Observed result |
| --- | --- |
| Completed runs imported | 3 |
| Stored genotype rows | 603 non-reference genotypes, with 201, 202 and 200 rows per run |
| Homozygous reference rows in the genotype table | 0 |
| Trait predictions | 6 across two traits, with 0 unknown outcomes |
| Evidence sources | 3 exact VCF records and 3 covering gVCF reference blocks |
| Observed earwax outcomes | 3 wet type |
| Observed lactase outcomes | 1 persistence marker and 2 lower-activity markers |
| Repeatability | A second import recognized all 603 genotype rows. A second prediction run recognized all 6 predictions. Both created zero rows. |

Targeted `bcftools` queries and `samtools faidx` confirmed the marker evidence and reference alleles. Acceptance of the original Homework 11 revision included 48 passing tests on PostgreSQL 16.16. The deployed UI was independently exercised in Chromium at desktop and mobile widths, including chart filters, keyboard access to evidence, and reader/editor behavior.

### Later CNV integration

The current source includes `CNVAnalysis`, `CNVCall`, authenticated CNV pages and a service-account API. `POST /api/v1/cnv/imports/` takes a JSON envelope with metadata and a TSV string. `GET /api/v1/cnv/imports/<key>/` retrieves import status. The API validates the checksum of the submitted TSV, record count, run identity, chromosome bounds, 1-based inclusive intervals and DEL/DUP types before writing. It creates an analysis and its calls atomically, supports identical replay, and reports conflicts on a reused key or fingerprint. CNV calling and orchestration are upstream responsibilities.

This is code present in the current snapshot. The coursework totals above describe the Homework 11 genotype and trait workflow. The optional importer can be exercised with `uv run pytest tests/test_cnv.py`. The concurrency case requires PostgreSQL. API access requires `REGISTRY_CNV_IMPORT_USER`, `REGISTRY_CNV_IMPORT_TOKEN_SHA256`, and a service account provisioned with `python manage.py setup_cnv_import`. Its settings are empty by default.

## Reproduce the application locally

### 1. Install and initialize

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). Run these commands from the repository root in a fresh checkout. The default local settings use SQLite.

```sh
uv sync --locked
uv run python manage.py migrate
uv run python manage.py setup_roles
```

### 2. Generate, import and predict

The generator creates two small indexed variant files and a compressed artificial FASTA with the expected target chromosome lengths. It creates `demo-data/` and writes absolute paths into the generated manifest. Use an unused output directory for another fixture generation.

```sh
uv run python -m scripts.make_demo_inputs
uv run python manage.py import_pipeline --manifest demo-data/manifest.json --limit 1 --dry-run
uv run python manage.py import_pipeline --manifest demo-data/manifest.json --limit 1
uv run python manage.py predict_traits --job synthetic-demo-run
```

On an empty database, the dry run reports two candidate genotype rows and rolls back. The real import creates a run and two genotype rows, one from the general selection and one at the earwax marker. The prediction command writes two results. The synthetic earwax result is wet type from a C/T VCF call. The synthetic lower-activity lactase result comes from a G/G reference block. Repeating the last two commands with the same files reports `created=0` and `existing=2` for each step.

A generated manifest refers to the generated files in its current directory. For another authorized dataset, use the same schema with its own single-sample, indexed GRCh38 files and distinct run keys. Use the same `--limit` on replay. The accepted range is 0 through 200, with 200 as the default. `--limit 0` retains eligible marker calls while skipping the general selection.

### 3. Open the dashboard

```sh
uv run python manage.py createsuperuser
uv run python manage.py runserver 127.0.0.1:8000
```

Open [the local dashboard](http://127.0.0.1:8000/) and sign in with the account just created. Search for `SYNTH-01`, open `synthetic-demo-run`, and expand both evidence cards. Click the chr16 bar to filter the genotype table. The `setup_roles` command creates the reader and editor groups. You can create users and assign those groups in `/admin/` to exercise the two permission levels.

### 4. Run checks

```sh
uv run ruff format --check
uv run ruff check
uv run ty check
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run pytest --cov=registry --cov-branch --cov-report=term -q
```

For PostgreSQL verification, provision an isolated database and set `REGISTRY_DB`, `REGISTRY_DB_HOST`, `REGISTRY_DB_PORT`, `REGISTRY_DB_USER` and `REGISTRY_DB_PASSWORD` in the environment. The test role needs permission to create a disposable test database. Run the same pytest command. For a deployment, `REGISTRY_PRODUCTION=1` requires PostgreSQL and a private `REGISTRY_SECRET_KEY` of at least 50 characters. Configure explicit `REGISTRY_ALLOWED_HOSTS`, apply migrations, run `python manage.py collectstatic --noinput` and start `gunicorn config.wsgi:application`. The optional `REGISTRY_HTTPS=1` settings assume a trusted HTTPS proxy. Local development uses a generated key when none is supplied, so sessions expire after restarting with a new key.

## Toolchain and recorded portfolio verification

| Component | Version |
| --- | --- |
| Python | 3.12 recommended, 3.12.4 used for the portfolio check |
| Django | 5.2.19 |
| psycopg / pysam | 3.3.9 / 0.24.1 |
| Gunicorn / WhiteNoise | 26.2.0 / 6.12.0 |
| PostgreSQL | 16.16 in recorded coursework acceptance |
| uv | 0.13.10 used for the portfolio check |
| Ruff / ty | 0.17.6 / 0.0.115 |
| pytest / pytest-django / pytest-cov | 9.2.0 / 4.14.0 / 7.1.0 |

According to the supplied portfolio verification record, on a fresh environment created from the lock file, the portfolio snapshot passed Ruff, ty, Django system checks and migration consistency checks. Its SQLite run reported **57 passed, 1 skipped**, with **93% combined line and branch coverage** for `registry`. The skipped case exercises concurrent CNV writers and requires PostgreSQL. The synthetic CLI workflow verified dry-run rollback, two imported genotype rows, two predictions and duplicate-free replay. Django's test client verified the dashboard, sample and run pages, the CNV list and HTTP 403 for a reader opening an edit form.

The portfolio contains source, migrations, tests, dependency metadata and the synthetic generator. Recorded coursework results are presented as aggregate counts. Credentials and real genomic data are supplied independently when configuring a deployment or using an authorized dataset.
