# Whole-Genome Sequencing Pipeline with Slurm

**Mikhail Shishmakov · MIPT · October 2026**

**Bioinformatics coursework · Slurm / sbatch**

## Introduction

Whole-genome sequencing produces large volumes of short reads. These raw sequences must be aligned to a reference genome, organized into indexed alignment files and analyzed before genetic variants can be interpreted.

The purpose of this project is to **automate the transition from paired-end Illumina FASTQ reads to a whole-genome BAM and regional variant calls** on an HPC cluster. It demonstrates how Docker/Singularity containers, Slurm job arrays and explicit job dependencies can make a multi-stage genomic analysis repeatable and resource-aware without submitting each step manually.

The workflow processes one biological sample per invocation. It aligns the input reads against the full reference genome, merges and marks duplicates, and then extracts a selected chromosome (chr22 by default) for variant calling. Whole-genome alignment should not be confused with whole-genome variant calling: the SNP/indel and STR outputs in this workflow are regional.

[**Pipeline entry point**](pipeline.sh) · [Slurm job definitions](jobs/) · [Validation tests](tests/smoke_test.py) · [Bioinformatics engineering](../)

## Pipeline map

![WGS workflow: paired-end FASTQ validation, reference indexing, Slurm alignment array, whole-genome BAM, regional SNP and STR calling, optional GIAB comparison and final quality control](figures/workflow.png)

[Diagram source](figures/workflow.dot)

## Methods and implementation

| Stage | Tools and purpose |
| --- | --- |
| [Input manifest](scripts/prepare_manifest.py) | Recognize paired reads, group lanes and libraries, validate file presence, allow explicit exclusions, track input metadata and prevent changes to an existing run. |
| [Reference indexing](jobs/index.sbatch) | BWA-MEM2 index of the full reference; validate an existing index against the reference signature before reuse. |
| [Alignment](jobs/align.sbatch) | BWA-MEM2 for paired-end alignment; SAMtools collate, fixmate and coordinate sort for each FASTQ chunk; merge chunks per read group. |
| [WGS merge](jobs/merge.sbatch) and [duplicate marking](jobs/markdup.sbatch) | Combine read-group BAMs, mark duplicates and index the whole-genome BAM. |
| [Region extraction](jobs/extract.sbatch) | Create and index a BAM for the selected contig. |
| [Small-variant calling](jobs/deepvariant.sbatch) | DeepVariant WGS model for regional SNP and indel calls (indexed VCF). |
| [STR genotyping](jobs/str.sbatch) | ExpansionHunter using a matching-assembly STR catalog filtered to the selected contig. |
| [Optional benchmark](jobs/benchmark.sbatch) | hap.py comparison against sample-matched truth VCF and high-confidence BED, when supplied. |
| [Final quality control](jobs/qc.sbatch) | Check BAM/VCF artifacts and indexes, summarize regional coverage, FILTER counts, optional STR results and benchmark metrics. |

## HPC orchestration and containers

The main Bash script submits independent Slurm jobs with `sbatch --parsable`, saves job IDs and links stages with `--dependency=afterok:<job-id>`. Each alignment array item handles one read group, with concurrent tasks limited by `--parallel`. The two variant-calling branches can run after successful region extraction; final QC waits for successful upstream jobs.

The [Dockerfiles](docker/) preserve the original tool images. The pipeline builds linux/amd64 Docker images with Buildx, exports them as archives and converts them into Singularity SIF images. Computation runs inside those images; raw reads and reference data are mounted rather than embedded in containers.

| Tool | Image version |
| --- | --- |
| BWA-MEM2 | 2.3 |
| SAMtools | 1.24 |
| DeepVariant | 1.10.0 |
| ExpansionHunter | 5.0.0 |
| hap.py | 0.3.15 |

The resource requests in each `.sbatch` file are preserved from the original coursework and should be adapted to a different cluster. Image tags are supplied by the original script; no container build was attempted during the portfolio cleanup.

## Reproduce the workflow

Use a Linux/amd64 Slurm environment with a shared filesystem, Python 3, GNU command-line utilities, Docker with Buildx, and Singularity. Provide indexed GRCh38 FASTA, paired FASTQ from one sample, and an assembly-matched STR catalog if STR genotyping is required.

From this directory, first check the input manifest without building containers or submitting jobs:

```bash
bash pipeline.sh --sample HG002 \
  --fastq-dir /path/to/reads \
  --reference /path/to/GRCh38.fa \
  --region chr22 --skip-str --validate-only
```

Submit to an available partition:

```bash
bash pipeline.sh --sample HG002 \
  --fastq-dir /path/to/reads \
  --reference /path/to/GRCh38.fa \
  --str-catalog /path/to/str-catalog.json \
  --region chr22 --partition YOUR_PARTITION --parallel 2
```

An explicit `--pairs-tsv` can be used instead of FASTQ directory discovery. The optional header is `RG<TAB>LIBRARY<TAB>R1_PATH<TAB>R2_PATH`; relative paths are resolved relative to the manifest. Use `--select-groups` or `--exclude-chunks` only when intentionally analyzing a subset. For benchmarking, provide both `--truth-vcf` and `--truth-bed` for the *same* sample and reference assembly. See `bash pipeline.sh --help` for all options.

## Outputs

| Path inside the run directory | Content |
| --- | --- |
| `meta/` | Input groups, excluded chunks, metadata fingerprint, reference signature, submitted job IDs |
| `lanes/` | BAM per read group |
| `wgs/` | Merged, duplicate-marked whole-genome BAM and index |
| `bam/` | Indexed regional BAM |
| `snp_indel/` | Regional DeepVariant VCF and index |
| `str/` | Optional STR genotype VCF and JSON |
| `benchmark/` | Optional hap.py comparison |
| `qc/` and `logs/` | Final QC report, duplicate statistics, alignment summaries and Slurm job logs |

## Validation and portfolio refactor

The original 821-line monolithic Bash script was reorganized into a 336-line entry point, separate Slurm jobs, Python input helpers and static Dockerfiles. Legacy cross-run BAM and index reuse, old sample-specific image aliases, and the ancillary heuristic sex-estimation branch were removed. The main alignment, duplicate-marking, regional variant calling, optional STR and optional truth-benchmarking algorithms were retained. No actual sequencing data are distributed here.

The prepared source passed Bash syntax checks (including embedded container commands), Python syntax checks, and three local smoke tests covering input validation, exclusion of incomplete pairs, changed-input detection and mocked Slurm scheduling. The mocked scheduling test verifies array sizing and the dependency graph with optional STR and benchmark stages.

```bash
python3 tests/smoke_test.py -v
```

Full alignment and variant calling were not rerun in the portfolio environment; genomic coverage and accuracy metrics are not reported here without the corresponding run artifacts.
