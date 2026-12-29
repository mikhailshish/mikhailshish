# Technical workflow: whole-genome trio analysis with Hail

**Mikhail Shishmakov · MIPT · November 2026**

[← Project overview](README.md)

This project builds and audits a whole-genome small-variant cohort for the public Genome in a Bottle benchmark trio HG002, HG003 and HG004. It starts with aligned whole-genome BAMs, calls variants per sample with DeepVariant, combines the gVCFs into a Hail Variant Dataset (VDS), and produces a dense MatrixTable for cohort statistics. It also reconstructs an indexed multisample gVCF from the saved VDS.

The recorded full audit passed. It checked **9,085,153 variant rows** and **9,456,232 alternate-allele records** against the genotypes in the saved MatrixTable. Selected aggregate measurements are included in [recorded-results.json](recorded-results.json). The figures below describe the original runs. The portable copy contains source and configuration for rerunning the workflow with externally obtained inputs.

## Architecture and algorithms

```text
Aligned BAMs + matching GRCh38 FASTA
    -> DeepVariant WGS calls by sample and region -> indexed sample VCFs and gVCFs
    -> normalized working gVCFs -> Hail sparse VDS -> dense MatrixTable
                                                      |-> sample QC and allele frequencies
                                                      |-> exon counts and KING kinship
    saved VDS + FASTA -> per-sample block reconstruction -> indexed cohort gVCF
    saved MatrixTable + VDS + frequency TSV + exon BED -> independent audit
```

| Stage | Implementation |
| --- | --- |
| Reference and regions | [reference.sh](reference.sh) downloads the NCBI GRCh38 no-alt plus hs38d1 assembly, verifies its published checksum, indexes the FASTA and compares contig names and lengths with each BAM header. It creates 25 BED partitions for chr1–22, chrX, chrY and the remaining contigs. |
| Calling and assembly | [call.sh](call.sh) maps the 75 Slurm array items to three samples and 25 partitions. Each item runs the DeepVariant WGS model with one shard per allocated CPU. [concat_checked.sh](concat_checked.sh) assembles the ordered parts and verifies per-contig record counts, sample IDs and indexed reference-block access. [finish.sh](finish.sh) preserves the alternate concatenate-and-sort implementation. |
| Joint cohort | [run.sh](cohort_analysis/run.sh) normalizes the symbolic ALT, removes the matching no-call reference-block records in the working copies and indexes them. [analysis.py](cohort_analysis/analysis.py) combines the inputs with the Hail VDS combiner. It densifies the VDS, resolves local alleles and genotypes into global GT and preserves GQ in the MatrixTable. VDS variant entries retain DP for the later audit. |
| QC and allele counts | The cohort table is keyed by locus and alleles. The script emits one frequency row for each ALT. AC counts copies of that ALT, AN counts called allele copies using the call ploidy, and AF is AC divided by AN. AF is missing when AN is zero. Call rate is the fraction of the three samples with defined GT. A targeted cross-check compares three matching sites with the original sample VCFs. |
| Exon overlap | [exons.py](cohort_analysis/exons.py) reads transcript exon starts and ends from the UCSC hg38 RefSeq Select and MANE subset and merges overlapping or adjacent exon intervals. Hail tests each variant's POS against this BED. SNP and indel totals count observed ALT alleles with AC greater than zero. The genotype totals count heterozygous and homozygous-alternate calls. The audit reports diploid homozygous-alternate and haploid ALT separately. |
| Kinship | Hail KING uses fully called, polymorphic, biallelic autosomal SNPs. Both alleles must have positive AC. One row is emitted per unique sample pair. |
| Export | [export_blocks.py](cohort_analysis/export_blocks.py) reconstructs allele lists from LA and exports LGT against those local lists. It maps VDS reference-block lengths to inclusive END coordinates and obtains REF from the FASTA. The batch wrapper merges the three sample streams with `bcftools merge --gvcf` and indexes the result. [check_export.py](cohort_analysis/check_export.py) checks sample names, allele-level genotypes at the three selected variants and a multibase reference block. |
| Independent audit | [audit_cohort.py](cohort_analysis/audit_cohort.py) reopens saved MT and VDS files and independently counts alleles and ploidy from GT. A streaming comparison checks every alternate-allele key and frequency field against the saved TSV, including missing AF and rounding to five significant digits. It also recomputes exon counts and reports per-sample DP, GQ and call rates. |

The sparse VDS separates reference blocks from variant records. The dense MatrixTable is the analysis representation. See the [Hail VDS documentation](https://hail.is/docs/0.2/vds/index.html).

## Inputs and outputs

### Inputs

- Three coordinate-sorted and indexed BAMs representing the public GIAB samples HG002, HG003 and HG004. The recorded run used approximately 60× whole-genome data. Obtain BAMs with a sequence dictionary matching the reference used here. The exact aligned study inputs are external to this package. The workflow begins with aligned BAMs. [NIST Genome in a Bottle](https://www.nist.gov/programs-projects/genome-bottle)
- The NCBI GRCh38 no-alt plus hs38d1 analysis-set FASTA with UCSC-style contig names. The reference script downloads and indexes it. [NCBI analysis-set directory](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids/)
- The UCSC hg38 `ncbiRefSeqSelect` table. The workflow derives a BED of exon intervals and records annotation checksums. The auditor expects the historical `select.bed` SHA-256 recorded in its source. If the upstream table has changed, obtain the matching archived annotation or retained BED to reproduce that audit. [UCSC RefSeq track documentation](https://genome.ucsc.edu/cgi-bin/hgTrackUi?db=hg38&g=refSeqComposite)

### Generated outputs

| Location | Content |
| --- | --- |
| `results/<sample>/` | Indexed sample VCF and gVCF, both BGZF-compressed |
| `cohort_analysis/annotation/` | Source annotation table, merged exon BED and checksum manifest |
| `cohort_analysis/<mode>/` | `cohort.vds/`, `cohort.mt/`, `frequencies.tsv`, `sample_qc.tsv`, `king.tsv`, `manual_check.json` and `exon_counts.json` |
| `cohort_analysis/<mode>/cohort.g.vcf.gz` | Indexed merge from the original sample gVCFs |
| `cohort_analysis/<mode>/export-<job-id>/` | VDS-derived sample streams and indexed `cohort.from_vds.g.vcf.gz` |
| `cohort_analysis/<audit-mode>-<job-id>/` | `audit.json`, expected frequencies, Hail log and temporary files. Regional mode also saves the verbatim regional TSV excerpt. |

## Recorded results

The full analysis retained 25 contigs. The exon mask intersected 143,678 variant rows. Observed alternate alleles included **83,625 SNPs** and **16,908 indels** in exons. Across the three samples there were **132,757 heterozygous** and **83,570 homozygous-alternate exonic calls**. The audited exon slice contained no haploid ALT calls.

| Public benchmark sample | GT call rate | Mean GQ | Mean DP in VDS variant entries | Exonic het | Exonic hom-alt |
| --- | ---: | ---: | ---: | ---: | ---: |
| HG002 | 92.555% | 38.39 | 56.67 | 43,761 | 28,195 |
| HG003 | 92.595% | 37.54 | 49.29 | 43,836 | 27,882 |
| HG004 | 92.638% | 38.29 | 56.62 | 45,160 | 27,493 |

Mean DP uses defined DP observations in sparse VDS variant entries. It excludes reference blocks and absent entries. The frequencies describe this trio. Of the 9,456,232 audited ALT rows, 145,653 had AN equal to zero and the required missing AF.

KING used **4,212,758 SNPs**. Estimated kinship was 0.22690 for HG002–HG003 and 0.22727 for HG002–HG004, consistent with the known parent–child relationships. The HG003–HG004 estimate was −0.037308, consistent with unrelated parents in this analysis.

The VDS-derived multisample gVCF was indexed and contained the three expected sample labels. Validation checked nine allele-level genotypes across three sites and a multibase reference block. The reconstruction retains the supported genotype and block fields, including GQ and MIN_DP where available. It writes reference blocks as diploid 0/0; original likelihoods and some source fields are absent. The checks were targeted and do not establish genome-wide equivalence with the caller's gVCFs.

An earlier pilot failed when its saved call rate used two present entries as the denominator at a site with one defined GT. A subsequent audit of the first million positions of chr1 used the full saved MT and VDS and scanned the original full TSV to EOF. It passed all **3,273 regional ALT rows**, including that control. The separate full audit later completed in **12 minutes 45 seconds** with two CPUs and a Slurm batch peak of approximately **3.59 GiB**. This measurement is specific to the recorded environment and workload.

The result summary contains aggregate fields derived from the saved successful audit. The original source data, callsets, matrices, logs and coursework records are external to this source package.

## Reproduce the workflow

### 1. Prepare Linux, tools and inputs

Use a Linux x86-64 compute environment with Slurm, Bash, GNU coreutils, awk, curl, gzip and system `samtools`. Install Singularity or Apptainer for the BAM-to-gVCF stage. [setup.sh](setup.sh) installs Miniforge, creates the analysis environment with Python 3.12 and OpenJDK 21, and installs the pinned Hail version from [requirements.txt](requirements.txt). It runs a small Hail/Spark smoke test and writes Conda and pip manifests to `software/`.

The recorded run used Python 3.12.16, Hail 0.2.140, PySpark 4.1.4, OpenJDK 21, bcftools 1.25, samtools 1.19.2 and a DeepVariant 1.10.0 image. The setup script pins Hail and the major Python and Java lines. The Conda solver selects the remaining compatible packages. Save the generated manifests to retain the exact environment of a new run.

The working directory is the unpacked project root. As an example, set these variables and stage each BAM with its `.bam.bai` sidecar in the matching sample directory.

```bash
export TRIO_BAM_ROOT="$PWD/data"
export TRIO_DEEPVARIANT_SIF="$PWD/data/deepvariant.sif"
export TRIO_CONTAINER_RUNTIME=apptainer
```

```text
data/<sample>/bam/<sample>.GRCh38.60x.1.bam
data/<sample>/bam/<sample>.GRCh38.60x.1.bam.bai
```

Use the CPU image with the WGS model. The recorded image was an external SIF. An upstream image at the same version provides an entry point for reproducing the workflow. Bitwise reproduction also requires the identical image and input alignments. [DeepVariant 1.10 quick start](https://github.com/google/deepvariant/blob/r1.10/docs/deepvariant-quick-start.md)

### 2. Run reference preparation and per-sample calling

Set `TRIO_PARTITION` to an available partition. Set the memory variables in the command examples to site-specific requests based on comparable workloads and measured peak memory. Run each stage from the directory shown and verify its exit state before advancing. The calling array declares one active item at a time.

```bash
sbatch --wait -p "${TRIO_PARTITION:?set the Slurm partition}" setup.sh
sbatch --wait -p "$TRIO_PARTITION" reference.sh
sbatch --wait -p "$TRIO_PARTITION" call.sh
sbatch --wait -p "$TRIO_PARTITION" --cpus-per-task=1 \
  --mem="${TRIO_CONCAT_MEM:?set memory for concatenation}" \
  concat_checked.sh HG002 HG003 HG004
```

To start at the Hail stage, prepare matching `ref/genome.fa`, `ref/genome.fa.fai`, and the three sample VCF/gVCF pairs and indexes under `results/<sample>/`. The loader uses the sample gVCFs and the manual check uses the sample VCFs. Identical final counts depend on using the same inputs.

### 3. Build the cohort and audit the saved full outputs

From `cohort_analysis/`, use the first megabase of chr1 for an initial run. Review its output and resource usage before requesting the full run. Use fresh output directories for new calculations. The wrappers assume a single compute node for Hail and a 3 GiB Spark driver.

```bash
cd cohort_analysis
sbatch --wait -p "$TRIO_PARTITION" \
  --mem="${TRIO_COHORT_PILOT_MEM:?set pilot memory}" run.sh pilot
sbatch --wait -p "$TRIO_PARTITION" \
  --mem="${TRIO_COHORT_FULL_MEM:?set full cohort memory}" run.sh full
```

The regional and full audit modes both read the existing `full/` outputs. The regional audit scans the original frequency TSV to EOF and compares only the fixed inclusive chr1 interval. Verify the regional report before submitting the full audit, as in the recorded workflow.

```bash
regional_job=$(sbatch --parsable --wait -p "$TRIO_PARTITION" \
  --mem="${TRIO_AUDIT_REGIONAL_MEM:?set regional audit memory}" audit_saved.sbatch regional)
regional_job=${regional_job%%;*}
python3 check_regional_gate.py "regional-${regional_job}/audit.json" "$(realpath full)"
```

After the gate prints PASS, run the full audit.

```bash
sbatch --wait -p "$TRIO_PARTITION" \
  --mem="${TRIO_AUDIT_FULL_MEM:?set full audit memory}" audit_saved.sbatch full
```

A successful full audit reports `mode=full` and `status=PASS`. The audit includes checks against recorded cohort dimensions, a fixed annotation digest and known control sites. It is an auditor for this cohort and these inputs. Check the batch exit and resource usage alongside the JSON.

```bash
sacct -j "${TRIO_JOB_ID:?set the Slurm job ID}" -P \
  -o JobID,State,ExitCode,Elapsed,ReqMem,MaxRSS
```

### 4. Export gVCF from the VDS

Run from `cohort_analysis/` after the corresponding `cohort.vds` and `manual_check.json` exist. The wrapper runs the export validation and uses a separate output directory for each job.

```bash
sbatch --wait -p "$TRIO_PARTITION" \
  --mem="${TRIO_EXPORT_MEM:?set export memory}" export_blocks.sbatch full
```

## Source package notes

This source package retains original code comments in Russian and English. Its shell wrappers accept local input and container paths and use the partition selected at submission. Python analysis and audit source are preserved. Keep local sequencing data, compute logs, package caches and generated outputs outside Git history.
