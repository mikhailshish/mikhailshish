#!/usr/bin/env bash
#SBATCH --cpus-per-task=12
#SBATCH --mem=32G
#SBATCH --time=03:55:00
#SBATCH --array=0-74%1
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
export PATH="$PWD/software/hail/bin:$PATH"
bam_root=${TRIO_BAM_ROOT:?"Set TRIO_BAM_ROOT to the directory containing the three sample directories"}
image=${TRIO_DEEPVARIANT_SIF:?"Set TRIO_DEEPVARIANT_SIF to the path of a DeepVariant SIF image"}
runtime=${TRIO_CONTAINER_RUNTIME:-singularity}
# Деление номера задачи на 25 даёт индекс образца, остаток — номер BED для него.
samples=(HG002 HG003 HG004)
sample=${samples[SLURM_ARRAY_TASK_ID / 25]}
part=$((SLURM_ARRAY_TASK_ID % 25))
target="$PWD/parts/$sample/$part"
[[ ! -d "$target" ]] || exit 0
mkdir -p "$(dirname "$target")"
# Сначала пишем во временный каталог. При ошибке он будет удалён, и участок можно повторить.
tmp=$(mktemp -d "$(dirname "$target")/.part-$part.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
# Входы монтируем только для чтения. Число шардов DeepVariant берём из запроса CPU в Slurm.
"$runtime" exec --cleanenv --bind "$PWD/ref:/ref:ro,$PWD/regions:/regions:ro,$bam_root/$sample/bam:/bam:ro,$tmp:/out" \
    "$image" /opt/deepvariant/bin/run_deepvariant \
    --model_type=WGS --reads="/bam/$sample.GRCh38.60x.1.bam" --ref=/ref/genome.fa \
    --sample_name="$sample" --regions="/regions/$part.bed" --num_shards="$SLURM_CPUS_PER_TASK" \
    --output_vcf=/out/calls.vcf.gz --output_gvcf=/out/calls.g.vcf.gz --intermediate_results_dir=/out/intermediate
# Переносим результат в parts только после проверки обоих VCF и их индексов.
for v in "$tmp"/calls*.gz; do tabix -l "$v" >/dev/null; done
test -s "$tmp/calls.vcf.gz.tbi"
test -s "$tmp/calls.g.vcf.gz.tbi"
rm -rf "$tmp/intermediate"
mv "$tmp" "$target"
