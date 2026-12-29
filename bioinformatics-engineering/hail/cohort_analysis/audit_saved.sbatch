#!/usr/bin/env bash
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --time=03:55:00
#SBATCH --job-name=trio-audit
set -euo pipefail
mode=${1:?pilot, regional or full}
case $mode in
  pilot) source_dir=pilot ;;
  regional|full) source_dir=full ;;
  *) exit 2 ;;
esac
bundle=$SLURM_SUBMIT_DIR
root=$(dirname "$bundle")
cd "$bundle"
# На вычислительном узле проверяем, что Python-скрипт совпадает с копией в манифесте.
sha256sum -c audit.sha256
hostname
# Выводим параметры, с которыми Slurm фактически запустил задание.
scontrol show job -o "$SLURM_JOB_ID"
export PATH="$root/software/hail/bin:$PATH" JAVA_HOME="$root/software/hail"
export PYSPARK_PYTHON="$root/software/hail/bin/python" SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_SUBMIT_ARGS="--driver-memory 3g pyspark-shell"
cd "$root/cohort_analysis"
# Аудит читает сохранённые результаты выбранного режима и пишет отчёт в каталог с JobID.
exec python "$bundle/audit_cohort.py" --mode "$mode" --source "$source_dir" --bed annotation/select.bed \
  --out "$bundle/$mode-$SLURM_JOB_ID"
