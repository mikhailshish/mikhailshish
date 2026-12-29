# Automated CNV Calling with Apache Airflow

**Mikhail Shishmakov · MIPT · Bioinformatics engineering**

An automated genomic workflow connecting copy-number variant (CNV) detection with the [Django Genomic Sample and Variant Registry](../django/). Apache Airflow coordinates computational tasks, validates output artifacts and transfers results to the registry for persistent storage and exploration.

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

## Project objectives

- Automate CNV analysis from sequencing inputs using a directed acyclic graph (DAG).
- Validate genomic inputs and output artifacts before publication.
- Connect computational results to a persistent genomic registry through an authenticated API.
- Support reproducible execution and avoid duplicate database records on repeated imports.

## Integration with Django

The [companion Django project](../django/) manages genomic samples, sequencing runs, variant evidence and marker interpretations. Its later CNV extension provides an import API, interval validation, checksum verification and atomic, replay-safe database imports. Airflow acts as the computational orchestration layer, while Django provides the application and persistence layer.

## Technology stack

Apache Airflow · Python · CNVpytor · SAMtools · Django · PostgreSQL · Docker · Singularity

## Availability

The original workflow was developed in an educational computing environment. The source archive has not yet been imported into this directory; this page currently documents the architecture rather than providing a complete runnable distribution.

[Bioinformatics engineering](../) · [Portfolio](../../)
