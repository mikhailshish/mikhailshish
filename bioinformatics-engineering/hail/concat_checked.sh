#!/usr/bin/env bash
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
export PATH="$PWD/software/hail/bin:$PATH"
mkdir -p results
for s in "$@"; do
 # Готовый каталог образца защищён от перезаписи.
 test ! -e "results/$s"
 tmp=$(mktemp -d "results/.$s.XXXXXX")
 for suffix in vcf.gz g.vcf.gz; do
   parts=()
   for i in {0..24}; do parts+=("parts/$s/$i/calls.$suffix"); done
   out="$tmp/$s.$suffix"
   # Суммируем число записей по каждому контигу во входных частях, чтобы сверить с итогом.
   expected=$(for p in "${parts[@]}"; do bcftools index -s "$p"; done | awk '{a[$1]+=$3} END{for(c in a)print c,a[c]}' | LC_ALL=C sort)
   # Части уже идут в нужном порядке. Режим --naive склеивает их без перекодирования.
   bcftools concat --naive -Oz -o "$out" "${parts[@]}"
   bcftools index -t "$out"
   test "$(bcftools query -l "$out")" = "$s"
   actual=$(bcftools index -s "$out" | awk '{print $1,$3}' | LC_ALL=C sort)
   test "$expected" = "$actual"
   # У gVCF выборочно проверяем, что сохранился хотя бы один блок с END больше POS.
   if [[ $suffix == g.vcf.gz ]]; then
     bcftools query -r chr1:1-1000000 -f '%POS\t%INFO/END\n' "$out" | awk '$2~/^[0-9]+$/ && $2>$1{ok=1} END{exit !ok}'
   fi
   echo "$s $suffix $(bcftools index -n "$out") records"
 done
 # Публикуем оба файла с индексами одним переносом каталога после проверок.
 mv -T "$tmp" "results/$s"
done
