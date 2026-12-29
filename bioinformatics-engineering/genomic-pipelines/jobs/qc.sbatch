#!/usr/bin/env bash
#SBATCH --job-name=fastq-qc
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=00:30:00
set -euo pipefail
singularity exec --cleanenv \
    --bind "$RUN_DIR:/run" --bind "$META_DIR:/meta:ro" \
    --env "SAMPLE=${SAMPLE},REGION=${REGION}" \
    "$SAMTOOLS_SIF" bash -s <<'CONTAINER'
set -euo pipefail
bam="/run/bam/${SAMPLE}.${REGION}.bam"
wgs="/run/wgs/${SAMPLE}.markdup.bam"
vcf="/run/snp_indel/${SAMPLE}.${REGION}.vcf.gz"
samtools quickcheck -v "$bam" "$wgs"
for f in "$bam.bai" "$wgs.bai" "$vcf" "$vcf.tbi"; do test -s "$f"; done
gzip -t "$vcf"
{
    printf 'FASTQ -> BAM -> VCF pipeline\nSample: %s\nRegion: %s\n' "$SAMPLE" "$REGION"
    printf 'Selected read groups: %s\n' "$(wc -l </meta/groups.tsv)"
    echo 'Read-group details:'; cat /meta/groups.tsv
    echo 'Excluded chunks:'; cat /meta/excluded.tsv
    echo "WGS BAM: $wgs"; echo "Regional BAM: $bam"; echo "DeepVariant VCF: $vcf"
    echo 'Coverage:'; samtools coverage -r "$REGION" "$bam"
    echo 'DeepVariant FILTER records:'
    gzip -dc "$vcf" | awk -F'\t' '!/^#/ {n[$7]++} END {for(f in n)print f,n[f]}'
    if [[ -s "/run/str/${SAMPLE}.${REGION}.str.vcf" ]]; then
        echo 'STR FILTER counts:'
        awk -F'\t' '!/^#/ {n[$7]++}END{for(f in n)print f,n[f]}' "/run/str/${SAMPLE}.${REGION}.str.vcf"
    fi
    if [[ -s "/run/benchmark/${SAMPLE}.${REGION}.summary.csv" ]]; then
        echo 'Truth benchmark (only high-confidence regions):'
        awk -F, 'NR==1{for(i=1;i<=NF;i++)a[$i]=i;next} $2=="PASS"&&($1=="SNP"||$1=="INDEL"){
            print $1,"precision=" $(a["METRIC.Precision"]),"recall=" $(a["METRIC.Recall"]),"F1=" $(a["METRIC.F1_Score"])
        }' "/run/benchmark/${SAMPLE}.${REGION}.summary.csv"
    fi
    echo 'Notes: only one sample per run; variant calling limited to selected contig.'
    echo 'Notes: STR call rate is not STR genotyping accuracy.'
} > /run/qc/summary_final.tmp
mv /run/qc/summary_final.tmp /run/qc/summary_final.txt
CONTAINER
