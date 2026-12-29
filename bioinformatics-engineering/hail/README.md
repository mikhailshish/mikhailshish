# Whole-Genome Trio Analysis with Hail

**Mikhail Shishmakov · MIPT · November 2026**

Genome in a Bottle (GIAB) coursework

This project develops a small-variant analysis workflow for the public Genome in a Bottle reference trio (HG002, HG003 and HG004). Starting with aligned whole-genome BAM files, the workflow calls variants with DeepVariant, builds a joint Hail Variant Dataset (VDS), converts it to a dense MatrixTable and calculates cohort-level and sample-level genomic statistics.

The project also includes a separate audit that independently recomputes allele counts from saved genotypes and validates the exported frequency table.

[**Technical workflow and run instructions**](WORKFLOW.md) · [Recorded results](recorded-results.json) · [Bioinformatics Pipelines and Software Engineering](../)

| Variant rows | ALT-allele records audited | KING input SNPs | Recorded full audit |
| ---: | ---: | ---: | :---: |
| 9,085,153 | 9,456,232 | 4,212,758 | **PASS** |

## Workflow architecture

```mermaid
flowchart TD
    A["GIAB HG002 / HG003 / HG004<br/>Aligned WGS BAMs and GRCh38 FASTA"] --> B["DeepVariant<br/>Per-sample, regional variant calling"]
    B --> C["Indexed VCF / gVCF<br/>bcftools assembly and checks"]
    C --> D["Hail VDS<br/>Sparse reference blocks and variant entries"]
    D --> E["Dense MatrixTable<br/>Global genotypes and quality scores"]
    E --> F["Sample QC and AC / AN / AF"]
    E --> G["Exon overlap and KING kinship"]
    D --> H["VDS-derived multisample gVCF"]
    D --> I["Independent cohort audit"]
    E --> I
    F --> I
    G --> I
```

The VDS preserves sparse genomic representations by separating reference blocks from variant records. Densification provides the genotype matrix required for downstream analyses.

## Analysis and validation

| Component | Method |
| --- | --- |
| [Variant calling](call.sh) | DeepVariant WGS model; Slurm array across 3 samples and 25 partitions |
| [Joint cohort analysis](cohort_analysis/analysis.py) | Hail VDS combiner, local-to-global allele mapping, dense MatrixTable and quality control |
| [Allele frequencies](cohort_analysis/analysis.py) | ALT-specific AC, ploidy-aware AN, AF = AC / AN, and call rate using all three samples |
| [Exon annotation](cohort_analysis/exons.py) | Merge exon intervals from UCSC hg38 RefSeq Select; classify variants by position |
| [Kinship](cohort_analysis/analysis.py) | KING on fully called, polymorphic, biallelic autosomal SNPs |
| [Independent audit](cohort_analysis/audit_cohort.py) | Recompute allele counts and ploidy directly from GT; compare every ALT-level frequency record |
| [gVCF reconstruction](cohort_analysis/export_blocks.py) | Reconstruct local allele lists and reference blocks from saved VDS and merge indexed sample gVCFs |

## Recorded results

### Sample quality control

| GIAB sample | Genotype call rate | Mean GQ | Mean DP¹ |
| --- | ---: | ---: | ---: |
| HG002 | 92.56% | 38.39 | 56.67 |
| HG003 | 92.60% | 37.54 | 49.29 |
| HG004 | 92.64% | 38.29 | 56.62 |

¹ Mean DP is calculated from defined DP observations in sparse VDS variant entries; it is not genome-wide mean coverage.

### Exonic variants

The exon mask overlapped 143,678 variant rows. Counts of observed alternative alleles and genotype calls were recorded separately.

| Metric | Count |
| --- | ---: |
| Exonic SNP ALT alleles | 83,625 |
| Exonic indel ALT alleles | 16,908 |
| Heterozygous exonic genotype calls | 132,757 |
| Homozygous-alternate exonic genotype calls | 83,570 |

### Family relatedness

| Pair | KING kinship coefficient | Expected relationship |
| --- | ---: | --- |
| HG002 ↔ HG003 | 0.22690 | Parent–child |
| HG002 ↔ HG004 | 0.22727 | Parent–child |
| HG003 ↔ HG004 | −0.03731 | Unrelated parents |

The estimates agree with the known relationships in the public GIAB benchmark trio.

### Independent audit

The recorded full audit compared all **9,456,232 ALT-level frequency records** with independently calculated allele counts from the saved MatrixTable. It checked the handling of missing genotypes, ploidy, the fixed call-rate denominator, missing AF when AN is zero, variant keys and exon totals. The portable audit code also includes synthetic mixed-ploidy and missing-genotype controls.

The reconstructed gVCF was validated at three selected variants and a multibase reference block. Reconstruction is not a lossless copy of the original DeepVariant output: it omits original likelihoods and some fields, and writes reference blocks as diploid 0/0. The checks are targeted rather than a genome-wide equivalence test.

Recorded figures are taken from the supplied aggregate summary and technical workflow, not a new whole-genome run. The source package was checked for Python and Bash syntax, the audit file checksum, and selected non-Hail logic using synthetic inputs.

## Data provenance and reproducibility

- **[NIST Genome in a Bottle (GIAB)](https://www.nist.gov/programs-projects/genome-bottle):** public reference trio HG002, HG003 and HG004; aligned WGS BAM files used in the original run are external to this repository.
- **[NCBI GRCh38 reference](https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids/):** no-alt plus hs38d1; reference identity and BAM contig dictionaries are checked.
- **[UCSC hg38 RefSeq Select](https://genome.ucsc.edu/cgi-bin/hgTrackUi?db=hg38&g=refSeqComposite):** source of exon intervals; the full auditor requires the historical annotation checksum.

The repository contains scripts, configuration and aggregate results only. Sequencing reads, callsets, reference files, Hail matrices, cluster logs and generated outputs are not included. The original source comments are preserved.

See [WORKFLOW.md](WORKFLOW.md) for the full execution sequence, required tools, environment details, input layout and Slurm commands.
