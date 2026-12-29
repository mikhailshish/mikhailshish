#!/usr/bin/env bash
#SBATCH -c 2
#SBATCH -t 03:55:00
#SBATCH -J vds-gvcf
set -euo pipefail
base=$SLURM_SUBMIT_DIR
root=$(dirname "$base")
mode=${1:?pilot or full}
[[ $mode == pilot || $mode == full ]]
export PATH="$root/software/hail/bin:$PATH" JAVA_HOME="$root/software/hail"
export SPARK_LOCAL_IP=127.0.0.1 PYSPARK_PYTHON="$root/software/hail/bin/python"
export PYSPARK_SUBMIT_ARGS="--driver-memory 3g pyspark-shell"
# Отдельный каталог с JobID хранит промежуточные файлы и результат этого запуска.
dest="$base/$mode/export-$SLURM_JOB_ID"
mkdir "$dest"
cd "$dest"
# Сначала строим по одному gVCF на образец из VDS, используя FASTA для референсных оснований.
python "$base/export_blocks.py" "$base/$mode/cohort.vds" "$root/ref/genome.fa"
file=cohort.from_vds.g.vcf.gz
# Объединяем файлы по образцам. Режим --gvcf согласует границы их референсных блоков.
bcftools merge --gvcf "$root/ref/genome.fa" -Oz -o "$file" HG00{2,3,4}.g.vcf.bgz
# Индекс нужен для адресной проверки генотипов и блоков без чтения всего файла.
tabix -p vcf "$file"
python "$base/check_export.py" "$file" "$base/$mode/manual_check.json"
