#!/usr/bin/env bash
#SBATCH --job-name=fastq-align
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=03:50:00
set -euo pipefail
row=$((SLURM_ARRAY_TASK_ID + 1))
IFS=$'\t' read -r RG LB < <(sed -n "${row}p" "$META_DIR/groups.tsv")
[[ -n "$RG" ]] || exit 1
READ_BINDS=()
while IFS= read -r d; do   #пути к fastq
    [[ -n "$d" ]] && READ_BINDS+=(--bind "$d:$d:ro")
done < "$META_DIR/fastq_dirs.txt"
if [[ -s "$LANE_DIR/${RG}.done" && -s "$LANE_DIR/${RG}.bam" ]]; then exit 0; fi
singularity exec --cleanenv \
    --env "RG=${RG},LB=${LB},SAMPLE=${SAMPLE},BWA_INDEX_BASE=$(basename "$INDEX_PREFIX")" \
    --bind "$META_DIR:/manifest:ro" \
    --bind "$INDEX_DIR:/index:ro" \
    --bind "$LANE_DIR:/lane" \
    "${READ_BINDS[@]}" \
    "$ALIGN_SIF" bash -s <<'CONTAINER'
set -euo pipefail
scratch="/lane/.tmp_${RG}_${SLURM_JOB_ID:-$$}"   #SCRATCH это временн каталог для промежут BAM и файлов сортирвоки
mkdir -p "$scratch"
trap 'rm -rf "$scratch"' EXIT
rm -f "/lane/${RG}.bam.tmp"
chunks=()
i=0
while IFS=$'\t' read -r r1 r2; do
    [[ -n "$r1" && -n "$r2" ]] || exit 1
    # Input parent directories were mounted at the same absolute paths.
    # GNU gzip returns code 2 for intact gzip streams with extra trailing bytes.
    # Accept ONLY that specific warning, never a truncated/corrupted FASTQ.
    for fq in "$r1" "$r2"; do
        if gzip_msg=$(gzip -t "$fq" 2>&1); then
            :
        else
            gzip_rc=$?
            # GNU gzip prefixes its warning with an empty line.
            while [[ "$gzip_msg" == $'\n'* ]]; do
                gzip_msg="${gzip_msg#$'\n'}"
            done
            if [[ $gzip_rc -eq 2 && $gzip_msg == *'decompression OK, trailing garbage ignored' && $gzip_msg != *$'\n'* ]]; then
                printf 'WARNING (accepted): %s\n' "$gzip_msg" >&2
            else
                printf 'ERROR: gzip check failed for %s: %s\n' "$fq" "$gzip_msg" >&2
                exit 1
            fi
        fi
    done
    readgroup="$(printf '@RG\tID:%s\tSM:%s\tLB:%s\tPL:ILLUMINA\tPU:%s' "$RG" "$SAMPLE" "$LB" "$RG")"
    bwa-mem2 mem -t 4 -R "$readgroup" "/index/${BWA_INDEX_BASE}" "$r1" "$r2" \
        | samtools view -u - \
        | samtools collate -@ 1 -O -u - \
        | samtools fixmate -m -u - - \
        | samtools sort -@ 2 -m 1G -T "$scratch/sort_${i}" \
            -o "$scratch/chunk_${i}.bam" -
    samtools quickcheck -v "$scratch/chunk_${i}.bam" #ОБЪЕДИНЯЕМ BAM-части одной READ Group
    chunks+=("$scratch/chunk_${i}.bam")
    ((i+=1))
done < "/manifest/${RG}.pairs.tsv"
(( i > 0 )) || { echo 'No FASTQ chunks for RG' >&2; exit 1; }
if ((i == 1)); then
    mv "${chunks[0]}" "/lane/${RG}.bam.tmp"
else
    samtools merge -@ 4 -o "/lane/${RG}.bam.tmp" "${chunks[@]}"
fi
samtools quickcheck -v "/lane/${RG}.bam.tmp"
mv "/lane/${RG}.bam.tmp" "/lane/${RG}.bam"
printf 'OK\n' > "/lane/${RG}.done"
CONTAINER
