# Automated CNV Calling and Genomic Data Integration with Apache Airflow

**Mikhail Shishmakov · MIPT · December 2026**

**Bioinformatics coursework · Homework 12 (Apache Airflow)**

This project automates copy-number variant (CNV) detection from GRCh38 sequencing alignments and extends the [Genomic Sample and Variant Registry (Django)](../django/) with an end-to-end computational workflow. It combines genomic data processing, containerized execution, workflow orchestration, artifact validation, and authenticated database integration.

[**Detailed workflow and deployment guide**](WORKFLOW.md) · [Main DAG](dags/cnv_pipeline.py) · [Pipeline modules](src/hw12_pipeline/) · [Tests](tests/)

| Analyses recorded | HG002 WGS calls | HG002 chr21 calls | Airflow tests recorded |
| :---: | :---: | :---: | :---: |
| 4 | 3,430 | 64 | 8 passed |

## System architecture

```mermaid
flowchart TD
    A[Genomic input data: FASTQ / BAM, GRCh38]
    subgraph AF[Apache Airflow]
      B[Input validation and alignment] --> C[CNV calling with CNVpytor]
      C --> D[TSV / VCF validation]
      D --> E[Authenticated HTTP export]
    end
    A --> B
    E -->|REST API| F
    subgraph DJ[Django Genomic Registry]
      F[CNV import, storage and filtering] --> G[Web interface and result exploration]
    end
    F --> H[(PostgreSQL)]
    style AF fill:#e7f4f2,stroke:#0d9488,color:#134e4a
    style DJ fill:#e8f5e9,stroke:#16a34a,color:#14532d
```

Airflow runs the workflow and verifies its artifacts; Django stores the validated results and exposes them through an authenticated web interface. Docker Compose manages the Airflow services, Redis and the PostgreSQL databases; a Linux host worker executes Singularity images.

## Scientific objective

CNVs are genomic intervals with altered copy number, including deletions (DEL) and duplications (DUP). CNVpytor aggregates sequencing read depth into genomic bins, partitions the signal and identifies candidate intervals with increased or decreased normalized coverage. The workflow supports chromosome 21 or whole-genome analysis, configurable bin sizes, and public Genome in a Bottle (GIAB) samples.

## Pipeline implementation

| Stage | Implementation |
| --- | --- |
| Input validation | Resolve the sample manifest, check GRCh38 reference and alignment indexes and contig lengths. |
| Alignment or reuse | Accept an existing BAM or align paired-end FASTQ with BWA-MEM and SAMtools; validate and index the BAM. |
| CNV calling | Run CNVpytor in Singularity to calculate read depth, generate histograms, partition the signal and call DEL/DUP intervals. |
| Artifact validation | Compare native TSV/VCF calls; normalize coordinates and fields; validate checksums and publish complete output directories atomically. |
| Import and verification | POST verified TSV and metadata through authenticated HTTP, then independently GET the analysis and confirm its identity, checksum and record count. |

The DAG includes branches for reusable alignments and CNV artifacts. Deterministic SHA-256 fingerprints capture input and configuration identity; matching, verified artifacts can be reused without recalculation. The verification and import stages still execute on a repeated run. XCom carries lightweight metadata rather than large genomic files.

## Integration with Django

The [Django registry](../django/) was developed in the preceding assignment to manage samples, sequencing runs, SNP genotypes and evidence-backed marker interpretations. This project extends its functionality to structural variants, via the CNV import API and analysis pages.

- **Airflow:** workflow scheduling, genomic computation, file validation, artifact reuse and HTTP delivery.
- **Django:** validate submitted sample and genomic intervals, event types, counts and TSV SHA-256; store analyses and calls in PostgreSQL within a single transaction.
- **Idempotency:** an identical import returns the existing analysis (HTTP 200); a new import creates an analysis (201); conflicts are rejected (409).
- **Interface:** browse CNV analyses, filter by chromosome and DEL/DUP, and inspect per-call metrics.

The integrated [Django registry snapshot](django_registry/) is retained for self-contained deployment of the Airflow workflow. The sibling Django project remains the standalone portfolio presentation of the preceding assignment.

## Recorded project results

All four analyses used GRCh38, the existing-BAM route and 1,000 bp bins.

| GIAB sample | Scope | CNV calls recorded in Django |
| --- | --- | ---: |
| HG002 | Chromosome 21 | 64 (50 DEL and 14 DUP) |
| HG002 | Whole genome (canonical nuclear chromosomes) | 3,430 |
| HG003 | Chromosome 21 | 71 |
| HG004 | Chromosome 21 | 62 |

The original HG002 chr21 acceptance run confirmed agreement between normalized TSV and VCF interval sets and the 64 database calls. Repeating the analysis skipped CNVpytor, revalidated the cached artifacts and returned the same Django analysis ID and call count. These figures are caller outputs from the original coursework, not measurements of sensitivity or precision against a truth set.

The supplied portfolio verification records report 8 passing Airflow tests and 57 passing Django SQLite tests with one PostgreSQL-only concurrency test skipped. The original PostgreSQL run recorded 58 passing tests. The original biological runs and full container stack were not rerun for this GitHub import.

## Technology stack

| Layer | Tools |
| --- | --- |
| Orchestration | Apache Airflow 3.4.0, TaskFlow, CeleryExecutor, Redis |
| Genomics | CNVpytor 1.3.2, BWA-MEM, SAMtools, pysam, GRCh38 |
| Containers | Docker Compose, Singularity CE |
| Application | Django 5.2, PostgreSQL, Gunicorn, WhiteNoise |
| Development | Python 3.12, uv lockfiles, pytest, Ruff, ty |

## Repository structure

| Path | Purpose |
| --- | --- |
| [dags/](dags/) | Main CNV DAG and Singularity smoke DAG |
| [src/hw12_pipeline/](src/hw12_pipeline/) | Input resolution, artifact checks, export normalization and custom operators |
| [containers/](containers/) · [scripts/](scripts/) | Container recipes, build scripts and host-worker launch |
| [manifests/](manifests/) | Public sample identifiers and example input paths |
| [django_registry/](django_registry/) | Integrated Django API, models, HTML pages and tests |
| [tests/](tests/) | Pipeline regression tests |
| [WORKFLOW.md](WORKFLOW.md) | Detailed architecture, Linux deployment, input preparation, execution and validation |

## Reproduce the workflow

Run from the `bioinformatics-engineering/airflow/` directory. Unit tests use generated fixtures and do not require real sequencing data or Singularity:

```bash
uv sync --locked --python 3.12
uv run pytest -q
```

For end-to-end execution, see the [detailed deployment guide](WORKFLOW.md), which covers Docker Compose, the Linux host worker, Singularity images, registry initialization, GIAB inputs and repeat-run verification.

The original full deployment operated in an educational environment; no public live demo is available. The portfolio contains no genomic input files, individual CNV exports, database dumps or deployment credentials.

[Bioinformatics engineering](../) · [Portfolio](../../)
