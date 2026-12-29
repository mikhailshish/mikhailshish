#!/usr/bin/env bash
#SBATCH -c 2
#SBATCH -t 03:55:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
root=$(dirname "$PWD")
export PATH="$root/software/hail/bin:$PATH" JAVA_HOME="$root/software/hail"
export SPARK_LOCAL_IP=127.0.0.1 PYSPARK_PYTHON="$root/software/hail/bin/python"
export PYSPARK_SUBMIT_ARGS="--driver-memory 3g pyspark-shell"
mode=${1:?pilot or full}
case $mode in pilot|full) ;; *) exit 2;; esac
mkdir -p "$mode" annotation
# Готовим объединённые интервалы экзонов из UCSC и сохраняем контрольные суммы аннотации.
if [[ ! -s annotation/select.bed ]]; then
    curl -fLsS --retry 3 https://hgdownload.soe.ucsc.edu/goldenPath/hg38/database/ncbiRefSeqSelect.txt.gz -o annotation/select.txt.gz
    python exons.py annotation/select.txt.gz "$root/ref/genome.fa.fai" > annotation/select.bed.tmp
    mv annotation/select.bed.tmp annotation/select.bed
    sha256sum annotation/select* > annotation/checksums
fi
cd "$mode"
# Для пилота ограничиваем чтение первым миллионом позиций chr1. Полный режим читает все записи.
regions=()
[[ $mode != pilot ]] || regions=(-r chr1:1-1000000)
inputs=()
for s in HG002 HG003 HG004; do
    src="$root/results/$s/$s.g.vcf.gz"
    inputs+=("$src")
    if [[ ! -s $s.vcf.bgz.tbi ]]; then
        # В рабочих копиях убираем строки с END в начале INFO и GT, начинающимся с `./`.
        # Символ <*> в ALT приводим к <NON_REF> перед импортом в Hail.
        bcftools view "${regions[@]}" "$src" | awk 'BEGIN{FS=OFS="\t"} /^#/{print;next} $8~/^END=/ && $10~/^\.\//{next} {gsub(/<\*>/,"<NON_REF>",$5);print}' | bgzip -c > "$s.vcf.bgz"
        tabix -p vcf "$s.vcf.bgz"
    fi
done
python ../analysis.py "$mode" "$root"
# Conventional multisample gVCF: reconcile overlapping END blocks on the same FASTA.
# Входы этой команды — исходные gVCF. Экспорт из cohort.vds выполняется отдельным скриптом.
bcftools merge "${regions[@]}" --gvcf "$root/ref/genome.fa" -Oz -o cohort.g.vcf.gz "${inputs[@]}"
tabix -f -p vcf cohort.g.vcf.gz
bcftools query -l cohort.g.vcf.gz
# Делаем выборочную проверку, что в итоговом gVCF читается хотя бы один INFO/END.
bcftools query -r chr1:1-1000000 -f '%INFO/END\n' cohort.g.vcf.gz | awk '$1~/^[0-9]+$/{ok=1}END{exit !ok}'
