#!/usr/bin/env bash
set -euo pipefail

output=$1
bam=$2
bai=$3
bin_size=$4
shift 4
chromosomes=("$@")
cd "$output"
mkdir -p .cache home
export HOME="$output/home"
export XDG_CACHE_HOME="$output/.cache"
export MPLCONFIGDIR="$output/.cache"
index_suffix=${bai##*.}
case "$index_suffix" in
    bai|csi) ;;
    *) printf 'Unsupported BAM index suffix: %s\n' "$bai" >&2; exit 2 ;;
esac
ln -s -- "$bam" input.bam
ln -s -- "$bai" "input.bam.$index_suffix"

tool=(cnvpytor -root sample.pytor -j 1 -chrom "${chromosomes[@]}")
# Preserve both the complete log and peak RSS for the BAM ingestion stage.
/usr/bin/time -v -o rd-time.txt "${tool[@]}" -rd input.bam > rd.log 2>&1 || { tail -n 40 rd.log >&2; exit 1; }
"${tool[@]}" -rg hg38 > reference.log 2>&1 || { tail -n 40 reference.log >&2; exit 1; }
for step in his partition call; do
    /usr/bin/time -v -o "$step-time.txt" "${tool[@]}" "-$step" "$bin_size" > "$step.log" 2>&1 \
        || { tail -n 40 "$step.log" >&2; exit 1; }
done
"${tool[@]}" -view "$bin_size" > export.log 2>&1 <<'VIEW'
set print_filename raw.tsv
print calls
set print_filename raw.vcf
print calls
quit
VIEW
if grep -E 'ERROR|CRITICAL|Traceback' -- rd.log reference.log his.log partition.log call.log export.log; then
    exit 1
fi
test -f raw.tsv
test -s raw.vcf
