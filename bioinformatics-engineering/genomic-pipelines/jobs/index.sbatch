#!/usr/bin/env bash
#SBATCH --job-name=fastq-index
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=86G
#SBATCH --time=03:50:00
set -euo pipefail
singularity exec --cleanenv \
    --bind "$REF_DIR:/ref:ro" --bind "$INDEX_DIR:/index" \
    --env "REF_NAME=${REF_NAME}" \
    "$ALIGN_SIF" bash -s <<'CONTAINER'
set -euo pipefail
bwa-mem2 index -p /index/ref "/ref/${REF_NAME}"
CONTAINER
# Write marker only after successful index build.
test -s "${INDEX_PREFIX}.bwt.2bit.64"
cp "$META_DIR/reference.signature" "$INDEX_DIR/reference.signature"
printf 'OK\n' > "$INDEX_DONE"
