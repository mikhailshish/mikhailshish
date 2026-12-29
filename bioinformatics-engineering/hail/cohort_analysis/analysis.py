"""Combine DeepVariant trio gVCFs, measure QC, exon variation and KING kinship."""
import json
import subprocess
import sys
from pathlib import Path

import hail as hl

mode, root = sys.argv[1], Path(sys.argv[2])
out = Path.cwd()
samples = ["HG002", "HG003", "HG004"]
hl.init(master="local[2]", tmp_dir=str(out / "tmp"))
# Регистрируем в Hail имена и длины контигов из того же FASTA, который использовался для вызова.
fai = (root / "ref/genome.fa.fai").read_text().splitlines()
lengths = {line.split()[0]: int(line.split()[1]) for line in fai}
rg = hl.ReferenceGenome("HG38hs38d1", list(lengths), lengths, x_contigs=["chrX"],
                        y_contigs=["chrY"], mt_contigs=["chrM"])
if mode == "pilot":
    intervals = [hl.Interval(hl.Locus("chr1", 1, rg), hl.Locus("chr1", 1_000_000, rg), includes_end=True)]
else:
    present = set()
    for sample in samples:
        index = subprocess.check_output(["bcftools", "index", "-s", str(out / f"{sample}.vcf.bgz")], text=True)
        present.update(line.split("\t")[0] for line in index.splitlines())
    assert present and present <= lengths.keys()
    # В полном режиме разбиваем присутствующие в gVCF контиги на окна для импорта.
    size = 1_000_000
    intervals = [hl.Interval(hl.Locus(c, p, rg), hl.Locus(c, min(p+size-1, n), rg), includes_end=True)
                 for c, n in lengths.items() if c in present for p in range(1, n+1, size)]
scope = {"intervals": intervals}
vds_path = str(out / "cohort.vds")
# Если готового VDS ещё нет, импортируем три gVCF и сохраняем GQ и MIN_DP у блоков.
if not (out / "cohort.vds/variant_data/_SUCCESS").exists():
    hl.vds.new_combiner(output_path=vds_path, temp_path=str(out / "combine-tmp"),
                        gvcf_paths=[str(out / f"{s}.vcf.bgz") for s in samples],
                        reference_genome=rg, gvcf_reference_entry_fields_to_keep=["GQ","MIN_DP"],
                        **scope).run()
vds = hl.vds.read_vds(vds_path)
# Строим таблицу по позициям вариантов. Референсные блоки помогают заполнить GT в этих позициях.
# unfilter_entries возвращает отфильтрованные ячейки как пропуски, чтобы call rate учитывал всех троих.
mt = hl.vds.to_dense_mt(vds).unfilter_entries()
# Переводим локальные номера аллелей LGT в индексы общего списка alleles через LA.
mt = mt.select_entries(GT=hl.vds.lgt_to_gt(mt.LGT, mt.LA), GQ=mt.GQ)
mt = mt.annotate_rows(stats=hl.agg.call_stats(mt.GT, mt.alleles),
                      call_rate=hl.agg.fraction(hl.is_defined(mt.GT)))
mt = mt.checkpoint(str(out / "cohort.mt"), overwrite=True)
assert set(mt.s.collect()) == set(samples)
hl.sample_qc(mt).cols().flatten().export(str(out / "sample_qc.tsv"))
rows = mt.rows()
# Делаем строку на каждый ALT. AC относится к этому ALT, AN — ко всем вызванным копиям аллелей.
freq = rows.select(alt=hl.range(1, hl.len(rows.alleles)), stats=rows.stats, call_rate=rows.call_rate).explode("alt")
freq.select(ALT=freq.alleles[freq.alt], AC=freq.stats.AC[freq.alt], AN=freq.stats.AN,
            AF=hl.or_missing(freq.stats.AN>0, freq.stats.AF[freq.alt]), call_rate=freq.call_rate).export(str(out / "frequencies.tsv"))
bed = hl.import_bed(str(out.parent / "annotation/select.bed"), reference_genome=rg)
# Отбираем варианты, у которых стартовая позиция попадает в объединённые интервалы экзонов.
ex = mt.filter_rows(hl.is_defined(bed[mt.locus]))
# Считаем SNP и инделы по наблюдаемым ALT, а het и hom_alt — по вызовам отдельных образцов.
variants = ex.aggregate_rows(hl.struct(
    SNP=hl.agg.sum(hl.sum(hl.range(1,hl.len(ex.alleles)).map(lambda i: hl.int(hl.is_snp(ex.alleles[0],ex.alleles[i]) & (ex.stats.AC[i]>0))))),
    indel=hl.agg.sum(hl.sum(hl.range(1,hl.len(ex.alleles)).map(lambda i: hl.int(hl.is_indel(ex.alleles[0],ex.alleles[i]) & (ex.stats.AC[i]>0)))))))
calls = ex.aggregate_entries(hl.struct(het=hl.agg.count_where(ex.GT.is_het()), hom_alt=hl.agg.count_where(ex.GT.is_hom_var())))
(out / "exon_counts.json").write_text(json.dumps({**dict(variants), **dict(calls)},indent=2))
auto = hl.literal({f"chr{i}" for i in range(1,23)})
# Для KING оставляем аутосомные биаллельные SNP с вызовами у всех троих и обоими аллелями в когорте.
k = mt.filter_rows(auto.contains(mt.locus.contig) & (hl.len(mt.alleles)==2) &
                   hl.is_snp(mt.alleles[0],mt.alleles[1]) & (mt.call_rate==1) &
                   (mt.stats.AC[1]>0) & (mt.stats.AC[0]>0))
kin = hl.king(k.GT, block_size=4096).entries()
kin.filter(kin.s_1 < kin.s).export(str(out / "king.tsv"))
# Independently fetch individual VCF calls for three shared biallelic records.
region = hl.parse_locus_interval("chr1:1-1000000",reference_genome=rg)
subset = hl.filter_intervals(mt,[region])
sites = subset.filter_rows((hl.len(subset.alleles)==2) & (subset.stats.AC[1]>0)).localize_entries("e","cols")
source = {}
for sample in samples:
    cmd = ["bcftools","query","-r","chr1:1-1000000","-f","%POS\t%REF\t%ALT[\t%GT]\n",
           str(root / "results" / sample / f"{sample}.vcf.gz")]
    source[sample] = {tuple(r[:3]):r[3] for r in (line.split("\t") for line in subprocess.check_output(cmd,text=True).splitlines())}
checked = []
order = mt.s.collect()
for row in sites.collect():
    key = (str(row.locus.position), *row.alleles)
    if not all(key in source[s] for s in samples):
        continue
    # Сверяем вызовы в порядке столбцов MT, затем вручную считаем AC, AN и AF.
    raw = [source[s][key].replace("|","/") for s in order]
    if any("." in gt for gt in raw):
        continue
    observed = [str(e.GT) for e in row.e]
    assert observed == raw
    alleles = [a for gt in raw for a in gt.split("/")]
    ac, an = alleles.count("1"), len(alleles)
    assert (ac,an)==(row.stats.AC[1],row.stats.AN)
    assert abs(ac/an-row.stats.AF[1]) < 1e-12
    checked.append(dict(position=str(row.locus),alleles=list(row.alleles),samples=order,VCF=raw,MT=observed,AC=ac,AN=an,AF=ac/an))
    if len(checked)==3: break
assert len(checked)==3
(out/"manual_check.json").write_text(json.dumps(checked,indent=2))
hl.stop()
