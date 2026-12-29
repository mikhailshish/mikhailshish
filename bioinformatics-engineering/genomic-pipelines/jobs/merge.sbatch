#!/usr/bin/env bash
#SBATCH --job-name=fastq-merge
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=03:50:00
set -euo pipefail
singularity exec --cleanenv --bind "$RUN_DIR:/run" --bind "$META_DIR:/manifest:ro" \
    --env "SAMPLE=${SAMPLE}" \
    "$SAMTOOLS_SIF" bash -s <<'CONTAINER'
set -euo pipefail
inputs=()
while IFS=$'\t' read -r rg lb; do
    test -s "/run/lanes/${rg}.done"
    test -s "/run/lanes/${rg}.bam"
    inputs+=("/run/lanes/${rg}.bam")
done < /manifest/groups.tsv
rm -f /run/wgs/merged.tmp.bam
samtools merge -@ 6 -o /run/wgs/merged.tmp.bam "${inputs[@]}" #Объединяет неск отсортированных ВАМ-файлов в 1
samtools quickcheck -v /run/wgs/merged.tmp.bam
mv /run/wgs/merged.tmp.bam "/run/wgs/${SAMPLE}.merged.bam"
printf 'OK\n' > /run/wgs/merge.done
CONTAINER
