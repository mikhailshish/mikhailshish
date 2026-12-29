#!/usr/bin/env bash
#SBATCH --job-name=fastq-extract
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --time=01:00:00
set -euo pipefail
singularity exec --cleanenv --bind "$RUN_DIR:/run" \
    --env "SAMPLE=${SAMPLE},REGION=${REGION}" \
    "$SAMTOOLS_SIF" bash -s <<'CONTAINER'
set -euo pipefail
rm -f "/run/bam/${SAMPLE}.${REGION}.tmp.bam"
samtools view -@ 3 -b -o "/run/bam/${SAMPLE}.${REGION}.tmp.bam" \
    "/run/wgs/${SAMPLE}.markdup.bam" "$REGION"
samtools quickcheck -v "/run/bam/${SAMPLE}.${REGION}.tmp.bam"
mv "/run/bam/${SAMPLE}.${REGION}.tmp.bam" "/run/bam/${SAMPLE}.${REGION}.bam"
samtools index -@ 3 "/run/bam/${SAMPLE}.${REGION}.bam"
CONTAINER
