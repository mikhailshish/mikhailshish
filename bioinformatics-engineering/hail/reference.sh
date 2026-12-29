#!/usr/bin/env bash
#SBATCH -c 1
#SBATCH --mem=2G
#SBATCH -t 02:00:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
bam_root=${TRIO_BAM_ROOT:?"Set TRIO_BAM_ROOT to the directory containing the three sample directories"}
mkdir -p ref regions
cd ref
name=GCA_000001405.15_GRCh38_no_alt_plus_hs38d1_analysis_set.fna
base=https://ftp.ncbi.nlm.nih.gov/genomes/all/GCA/000/001/405/GCA_000001405.15_GRCh38/seqs_for_alignment_pipelines.ucsc_ids
curl -fsSL --retry 3 "$base/md5checksums.txt" -o checksums.txt
curl -fsSL --retry 3 "$base/$name.gz" -o "$name.gz"
# Перед распаковкой сверяем контрольную сумму скачанного FASTA с опубликованной NCBI.
awk -v f="$name.gz" '$2==f || $2=="./"f {print $1"  "f}' checksums.txt | md5sum -c -
gzip -dc "$name.gz" > genome.fa
samtools faidx genome.fa
for s in HG002 HG003 HG004; do
    bam="$bam_root/$s/bam/$s.GRCh38.60x.1.bam"
    test -s "$bam.bai"
    samtools quickcheck "$bam"
    samtools view -H "$bam" > "$s.header"
    # Сравниваем имена и длины всех контигов в заголовке BAM и индексе FASTA.
    diff <(awk -F '\t' '/^@SQ/{print substr($2,4)"\t"substr($3,4)}' "$s.header" | LC_ALL=C sort) <(cut -f1,2 genome.fa.fai | LC_ALL=C sort)
done
# Keep each contig intact. Pool smaller contigs into a final BED.
python3 - <<'PY'
from pathlib import Path
rows = [line.split()[:2] for line in Path("genome.fa.fai").read_text().splitlines()]
primary = {f"chr{i}" for i in range(1, 23)} | {"chrX", "chrY"}
for idx, name in enumerate([f"chr{i}" for i in range(1,23)] + ["chrX","chrY","other"]):
    members = [(c,n) for c,n in rows if (c not in primary if name=="other" else c==name)]
    assert members
    # В BED целый контиг записывается как полуоткрытый интервал от 0 до его длины.
    Path(f"../regions/{idx}.bed").write_text("".join(f"{c}\t0\t{n}\n" for c,n in members))
PY
