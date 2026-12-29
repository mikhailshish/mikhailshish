# Genomic Sample and Variant Registry

**Mikhail Shishmakov · MIPT · December 2026**

**Bioinformatics coursework · Homework 11 (Django)**

A Django application for managing genomic samples and completed variant-calling runs. The registry imports selected genotypes from indexed VCF and gVCF files, connects them to sequencing and pipeline metadata, and calculates educational single-marker trait predictions with traceable evidence.

[**Detailed workflow and local setup**](WORKFLOW.md) · [Data model](registry/models.py) · [Test suite](tests/) · [Bioinformatics engineering](../)

| Recorded runs | Stored non-reference genotypes | Trait interpretations | Unknown outcomes |
| :---: | :---: | :---: | :---: |
| 3 | 603 | 6 | 0 |

## Interface preview

| Sign-in | Sample registry |
| :---: | :---: |
| <a href="figures/login.webp"><img src="figures/login.webp" alt="Django registry sign-in screen" width="410"></a> | <a href="figures/sample-registry.webp"><img src="figures/sample-registry.webp" alt="Searchable registry of the public GIAB trio HG002, HG003 and HG004" width="410"></a> |

*Original Russian-language interface: authentication and searchable GIAB sample registry. The full web service was deployed and operated exclusively on the MIPT educational server; no public live demo is available.*

## Architecture

![Architecture of the Django genomic registry, from genomic pipeline artifacts and authenticated browser requests to the ORM, database and evidence views, with the later CNV importer](figures/architecture.png)

[Diagram source](figures/architecture.dot)

## Core functionality

| Component | Implementation |
| --- | --- |
| [Genomic metadata registry](registry/models.py) | Projects, participants, samples, sequencing libraries, pipeline versions, runs and artifacts linked through a relational schema |
| [Variant import](registry/ingest.py) | Validate manifest and artifact identity, import selected biallelic SNP genotypes, preserve provenance and prevent duplicate records |
| [Indexed variant and reference queries](registry/variants.py) | Use pysam to retrieve exact VCF records or covering gVCF reference blocks, check GRCh38 coordinates, REF, genotype quality and depth |
| [Trait interpretation and evidence](registry/predictions.py) | Deterministic versioned single-marker rules, including an explicit unknown result when evidence is insufficient |
| [Web application](registry/views.py) | Authenticated dashboard, sample search and pagination, run detail pages, charts and evidence cards; group-based read/edit permissions and CSRF-protected forms |
| [Persistence and deployment](config/settings.py) | Django ORM and migrations; PostgreSQL for deployment, SQLite for local development; Gunicorn and WhiteNoise production configuration |

## From variants to evidence-backed predictions

1. Validate the JSON manifest, reference and indexed VCF/gVCF files.
2. Select up to 200 non-reference biallelic SNP genotypes per run, with the two trait markers retrieved independently of this limit.
3. Check genomic coordinates, REF alleles and genotype evidence. Require genotype quality (GQ) of at least 20 and depth of at least 8; use MIN_DP for a covering gVCF reference block when available.
4. Calculate the marker interpretation and save its rule version, genotype, quality measures, and source artifact.
5. Present the stored results in the registry and verify that identical repeat imports do not duplicate records.

| GRCh38 marker | Gene / locus | Educational interpretation |
| --- | --- | --- |
| rs17822931 | ABCC11 | Wet or dry earwax type |
| rs4988235 | MCM6/LCT | Marker associated with lactase persistence |

These deterministic rules demonstrate evidence handling and provenance, not clinical or diagnostic prediction. The lactase-persistence association is population dependent.

## Recorded coursework results

Three completed upstream whole-genome runs were imported. The workflow recorded six marker interpretations, supported by three exact VCF records and three covering gVCF reference blocks. Repeating the import and prediction commands created no duplicate rows.

| Validation stage | Recorded result |
| --- | --- |
| Original Homework 11 acceptance (PostgreSQL) | 48 tests passed |
| Current source snapshot (SQLite, including later CNV integration) | 57 passed, 1 skipped |
| Combined line and branch coverage of registry | 93% |

The skipped test requires PostgreSQL to exercise concurrent CNV imports. Results are reported from the supplied coursework and portfolio verification records. During the portfolio review, all Python sources and dependency TOML files passed syntax parsing, and the standalone marker interpreters passed tests of supported and unsupported genotypes. The full Django suite was not rerun here because the locked dependencies were not available in the local package cache.

## Later CNV integration

The source snapshot also includes the subsequent assignment's [CNV import API](registry/cnv_api.py), [validation logic](registry/cnv.py) and authenticated CNV pages. The API validates the checksum of a submitted TSV, genomic intervals, event types and record counts, and uses an atomic import supporting identical replay. The Homework 11 figures above relate to the genotype and trait registry rather than this later extension. See the [companion Airflow CNV pipeline](../airflow/) for the orchestration layer, integrated deployment and recorded CNV results.

## Run locally

The repository includes a synthetic data generator, so no real genomic files are required for the local demo.

```bash
uv sync --locked
uv run python manage.py migrate
uv run python manage.py setup_roles
uv run python -m scripts.make_demo_inputs
uv run python manage.py import_pipeline --manifest demo-data/manifest.json --limit 1
uv run python manage.py predict_traits --job synthetic-demo-run
uv run python manage.py createsuperuser
uv run python manage.py runserver 127.0.0.1:8000
```

Open the local dashboard and search for `SYNTH-01`. See [WORKFLOW.md](WORKFLOW.md) for detailed setup, the data schema, PostgreSQL deployment, repeatability checks, and testing instructions.

No genomic input data, deployment credentials, database dumps or server logs are included. Original source code, interface language and comments are preserved.
