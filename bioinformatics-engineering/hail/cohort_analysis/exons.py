"""Convert UCSC genePredExt to a union of zero-based half-open exon intervals."""
import gzip
import sys
from collections import defaultdict

contigs = {line.split()[0] for line in open(sys.argv[2])}
intervals = defaultdict(list)
with gzip.open(sys.argv[1], "rt") as stream:
    for line in stream:
        fields = line.rstrip().split("\t")
        chrom = fields[2]
        # Пропускаем контиги, которых нет в индексе используемого FASTA.
        if chrom not in contigs:
            continue
        # Читаем пары начал и концов экзонов и сверяем их число с полем exonCount.
        starts, ends = [list(map(int, col.rstrip(",").split(","))) for col in fields[9:11]]
        assert len(starts) == len(ends) == int(fields[8])
        intervals[chrom].extend(zip(starts, ends))
for chrom, pairs in sorted(intervals.items()):
    merged = []
    for start, end in sorted(pairs):
        assert 0 <= start < end
        # Объединяем пересекающиеся и соседние интервалы, чтобы каждый участок был представлен один раз.
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start, end])
    # Координаты уже подходят для BED. Начало включается, конец исключается.
    for start, end in merged:
        print(chrom, start, end, sep="\t")
