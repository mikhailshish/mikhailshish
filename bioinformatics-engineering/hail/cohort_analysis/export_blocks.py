"""Reconstruct per-sample gVCF streams from Hail VDS, without the caller VCFs."""
import sys
from pathlib import Path

import hail as hl

source, fasta = map(Path, sys.argv[1:])
hl.init(master="local[2]", tmp_dir=str(Path.cwd() / "tmp"))
vds = hl.vds.read_vds(str(source))
rg = vds.reference_data.locus.dtype.reference_genome
# Подключаем FASTA, чтобы взять букву REF в начале каждого референсного блока.
rg.add_sequence(str(fasta), str(fasta) + ".fai")
for sample in ["HG002", "HG003", "HG004"]:
    # Берём блоки выбранного образца. После фильтра по образцу оставляем строки, где есть LEN.
    ref = vds.reference_data
    ref = ref.filter_cols(ref.s == sample)
    ref = ref.filter_rows(hl.agg.any(hl.is_defined(ref.LEN)))
    # LEN включает первую позицию, поэтому включительная граница END равна POS + LEN - 1.
    ref = ref.annotate_rows(info=hl.struct(END=ref.locus.position + hl.agg.max(ref.LEN) - 1))
    ref = ref.key_rows_by("locus", alleles=[ref.locus.sequence_context(), "<NON_REF>"])
    # Референсный блок записываем как диплоидный 0/0, GQ и MIN_DP берём из VDS.
    ref = ref.select_entries(GT=hl.call(0, 0), GQ=ref.GQ, MIN_DP=ref.MIN_DP)

    var = vds.variant_data
    var = var.filter_cols(var.s == sample)
    var = var.filter_rows(hl.agg.any(hl.is_defined(var.LA)))
    # LA выбирает аллели образца из общего списка. Например, [0, 2] из [A, C, G] даёт [A, G].
    # LGT=0/1 в таком локальном списке означает A/G, поэтому при этой раскладке его можно записать как GT.
    var = var.annotate_rows(local_indices=hl.agg.take(var.LA, 1)[0])
    var = var.key_rows_by("locus", alleles=var.local_indices.map(lambda i: var.alleles[i]).append("<NON_REF>"))
    # У варианта END отсутствует. Поле оставляем пустым, чтобы схема строк совпадала со схемой блоков.
    var = var.select_rows(info=hl.struct(END=hl.missing(hl.tint32)))
    var = var.select_entries(GT=var.LGT, GQ=var.GQ, MIN_DP=var.MIN_DP)
    # Соединяем строки блоков и вариантов для одного образца, затем записываем gVCF с индексом.
    merged = ref.select_rows("info").select_globals().union_rows(var.select_globals())
    hl.export_vcf(merged, str(Path.cwd() / f"{sample}.g.vcf.bgz"), tabix=True,
                  metadata={"info": {"END": {"Number": "1", "Type": "Integer",
                                              "Description": "Inclusive reference block end"}}})
hl.stop()
