#!/usr/bin/env bash
#SBATCH --job-name=fastq-snp
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=03:50:00
set -euo pipefail
singularity exec --cleanenv \
    --bind "$RUN_DIR/bam:/bam:ro" --bind "$REF_DIR:/ref:ro" \
    --bind "$RUN_DIR/snp_indel:/output" \
    "$DV_SIF" /opt/deepvariant/bin/run_deepvariant \
        --model_type=WGS --ref="/ref/${REF_NAME}" \
        --reads="/bam/${SAMPLE}.${REGION}.bam" --regions="$REGION" \
        --output_vcf="/output/${SAMPLE}.${REGION}.vcf.gz" \
        --intermediate_results_dir=/output/intermediates \
        --num_shards="$SLURM_CPUS_PER_TASK"
test -s "$DV_VCF" && test -s "$DV_VCF.tbi"
