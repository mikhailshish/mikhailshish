#!/usr/bin/env bash
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
mkdir -p software
cd software
if [[ ! -x miniforge/bin/conda ]]; then
    version=26.9.4-2
    file=Miniforge3-Linux-x86_64.sh
    sha=bbaf16b3897da24c4be50315934ba74848f617b4495982841d6a0a60e0edbbdf
    # Используем локальный установщик только при совпадении SHA-256. Новую загрузку тоже проверяем.
    if ! printf '%s  %s\n' "$sha" "$file" | sha256sum --status -c -; then
        url="https://github.com/conda-forge/miniforge/releases/download/$version"
        curl -fLsS --retry 3 -o "$file.part" "$url/Miniforge3-$version-Linux-x86_64.sh"
        printf '%s  %s\n' "$sha" "$file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
    bash "$file" -b -p "$PWD/miniforge"
fi
# Для анализа создаём отдельное окружение с Python, Java для Spark и bcftools.
prefix="$PWD/hail"
if [[ ! -x "$prefix/bin/python" ]]; then
    miniforge/bin/conda create -y -p "$prefix" --override-channels -c conda-forge -c bioconda python=3.12 openjdk=21 libopenblas liblapack pip bcftools
fi
export PATH="$prefix/bin:$PATH" JAVA_HOME="$prefix" SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_PYTHON="$prefix/bin/python"
python -m pip install -r "$SLURM_SUBMIT_DIR/requirements.txt"
python - <<'PY'
import hail as hl
# Проверяем запуск Spark простой операцией Hail с заранее известным результатом.
hl.init(master="local[2]", default_reference="GRCh38")
assert hl.utils.range_table(3).count() == 3
print("Hail OK", hl.__version__)
hl.stop()
PY
# Сохраняем состав окружения, чтобы потом можно было сверить версии пакетов.
miniforge/bin/conda list -p "$prefix" --explicit > conda-explicit.txt
python -m pip freeze > pip-freeze.txt
