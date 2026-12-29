#!/usr/bin/env bash
#SBATCH --job-name=fastq-markdup
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=03:50:00
set -euo pipefail
singularity exec --cleanenv --bind "$RUN_DIR:/run" \
    --env "SAMPLE=${SAMPLE}" \
    "$SAMTOOLS_SIF" bash -s <<'CONTAINER'
set -euo pipefail
rm -f "/run/wgs/${SAMPLE}.markdup.tmp.bam"
samtools markdup -@ 6 --use-read-groups -f /run/qc/markdup.stats.txt \
    "/run/wgs/${SAMPLE}.merged.bam" "/run/wgs/${SAMPLE}.markdup.tmp.bam"
samtools quickcheck -v "/run/wgs/${SAMPLE}.markdup.tmp.bam"
mv "/run/wgs/${SAMPLE}.markdup.tmp.bam" "/run/wgs/${SAMPLE}.markdup.bam"
samtools index -@ 6 "/run/wgs/${SAMPLE}.markdup.bam"
samtools idxstats "/run/wgs/${SAMPLE}.markdup.bam" > /run/qc/wgs.idxstats.tsv # QC: число картированных и некартированных записей по контигам.
CONTAINER
