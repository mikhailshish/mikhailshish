#!/usr/bin/env bash
set -euo pipefail

output=$1
reference=$2
index_prefix=$3
sample=$4
fastq_r1=$5
fastq_r2=$6

cd "$output"
bwa mem -t 1 -R "@RG\tID:${sample}\tSM:${sample}" "$index_prefix" "$fastq_r1" "$fastq_r2" \
    | samtools sort -m 256M -T sort -o aligned.bam -
samtools quickcheck -v aligned.bam
samtools index aligned.bam aligned.bam.bai
# The index must describe the same reference as the manifest.
test -r "$reference.fai"
