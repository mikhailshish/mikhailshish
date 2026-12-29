#!/usr/bin/env bash
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 03:55:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
export PATH="$PWD/software/hail/bin:$PATH"
mkdir -p results
# Этот вариант сборки сортирует записи после конкатенации. Для сдачи использовали concat_checked.sh.
for sample in HG002 HG003 HG004; do
    [[ ! -d results/$sample ]] || continue
    tmp=$(mktemp -d "$PWD/results/.$sample.XXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    for suffix in vcf.gz g.vcf.gz; do
        inputs=()
        for part in {0..24}; do inputs+=("$PWD/parts/$sample/$part/calls.$suffix"); done
        out="$tmp/$sample.$suffix"
        # Разрешаем перекрытия между частями, затем восстанавливаем координатный порядок перед индексацией.
        bcftools concat -a -Ou "${inputs[@]}" | bcftools sort -m 2G -T "$tmp/sort.XXXXXX" -Oz -o "$out"
        bcftools index -t "$out"
        # Проверяем имя образца, наличие записей и хотя бы один числовой END у gVCF.
        [[ $(bcftools query -l "$out") == "$sample" ]]
        [[ $(bcftools index -n "$out") -gt 0 ]]
        if [[ $suffix == g.vcf.gz ]]; then
            bcftools query -f '%INFO/END\n' "$out" | awk '$1~/^[0-9]+$/{found=1} END{exit !found}'
        fi
    done
    # Публикуем каталог образца только после проверок обеих версий файла.
    mv "$tmp" "results/$sample"
    trap - EXIT
done
