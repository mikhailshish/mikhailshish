#!/usr/bin/env bash
#SBATCH --job-name=fastq-happy
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=02:00:00
set -euo pipefail
TRUTH_DIR="$(dirname "$TRUTH_VCF")"; TRUTH_NAME="$(basename "$TRUTH_VCF")"
singularity exec --cleanenv \
    --bind "$REF_DIR:/ref:ro" --bind "$TRUTH_DIR:/truth:ro" \
    --bind "$RUN_DIR/snp_indel:/calls:ro" --bind "$META_DIR:/meta:ro" \
    --bind "$RUN_DIR/benchmark:/output" \
    "$HAPPY_SIF" hap.py "/truth/${TRUTH_NAME}" \
        "/calls/${SAMPLE}.${REGION}.vcf.gz" \
        -f /meta/confident_region.bed -r "/ref/${REF_NAME}" \
        -l "$REGION" --engine xcmp --pass-only \
        --threads="$SLURM_CPUS_PER_TASK" -o "/output/${SAMPLE}.${REGION}"
test -s "$BENCH_CSV"
