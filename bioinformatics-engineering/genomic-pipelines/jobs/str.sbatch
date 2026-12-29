#!/usr/bin/env bash
#SBATCH --job-name=fastq-str
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=02:00:00
set -euo pipefail
CAT_DIR="$META_DIR"; CAT_NAME="str_catalog.region.json"
singularity exec --cleanenv \
    --bind "$RUN_DIR/bam:/bam:ro" --bind "$REF_DIR:/ref:ro" \
    --bind "$CAT_DIR:/catalog:ro" --bind "$RUN_DIR/str:/output" \
    "$STR_SIF" ExpansionHunter \
        --reads="/bam/${SAMPLE}.${REGION}.bam" \
        --reference="/ref/${REF_NAME}" \
        --variant-catalog="/catalog/${CAT_NAME}" \
        --output-prefix="/output/${SAMPLE}.${REGION}.str" \
        --threads="$SLURM_CPUS_PER_TASK" --analysis-mode streaming
test -s "$STR_VCF" && test -s "$STR_JSON"
