"""Audit the saved HW8 cohort without rebuilding or modifying its inputs."""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
from itertools import groupby, zip_longest
from pathlib import Path


SAMPLES = {"HG002", "HG003", "HG004"}
REFERENCE = "HG38hs38d1"
AUTOSOMES = {f"chr{i}" for i in range(1, 23)}
FULL_CONTIGS = AUTOSOMES | {"chrX", "chrY", "chrM"}
FULL_ROWS = 9_085_153
FULL_KING_ROWS = 4_212_758
BED_SHA256 = "de8dc13d63ec727a638b598782387b308bdbb6e2b39421d7bdcd6cc4fb97d08b"
MISSING_AF = "NA"
REGION_CONTIG, REGION_START, REGION_END = "chr1", 1, 1_000_000
FREQUENCY_HEADER = b"locus\talleles\tALT\tAC\tAN\tAF\tcall_rate"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract_region(source, destination, contig_lengths):
    """Scan to EOF; preserve the header and every regional row byte-for-byte."""
    digest = hashlib.sha256()
    selected = scanned = 0
    with source.open("rb") as src, destination.open("xb") as dst:
        header = src.readline()
        require(header.rstrip(b"\r\n") == FREQUENCY_HEADER, "Unexpected full TSV header")
        digest.update(header)
        dst.write(header)
        for line in src:
            scanned += 1
            digest.update(line)
            locus, sep, _ = line.partition(b"\t")
            chrom, colon, pos = locus.rpartition(b":")
            require(sep and colon and pos.isdigit(), f"Invalid locus on TSV line {scanned + 1}")
            name, position = chrom.decode("ascii"), int(pos)
            require(1 <= position <= contig_lengths.get(name, 0),
                    f"Out-of-bounds locus on TSV line {scanned + 1}: {locus!r}")
            if name == REGION_CONTIG and REGION_START <= position <= REGION_END:
                dst.write(line)
                selected += 1
    require(selected > 0, "No full TSV rows in fixed region")
    return dict(source_sha256=digest.hexdigest(), selected_sha256=sha256(destination),
                rows_scanned=scanned, rows_selected=selected)


def read_groups(stream, columns, contig_rank):
    reader = csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE, strict=True)
    require(reader.fieldnames == columns, f"Unexpected header: {reader.fieldnames}")
    previous = (-1, -1)
    # Проверяем порядок позиций по референсу и держим в памяти только строки одной позиции.
    for locus, rows in groupby(reader, key=lambda row: row["locus"]):
        chrom, pos = locus.rsplit(":", 1)
        order = (contig_rank[chrom], int(pos))
        require(order[1] > 0 and order > previous, f"Invalid, unsorted or repeated locus: {locus}")
        previous = order
        group = {}
        canonical_keys = set()
        for row in rows:
            require(None not in row and all(row[col] is not None for col in columns),
                    f"TSV line {reader.line_num}: expected {len(columns)} fields")
            alleles = json.loads(row["alleles"])
            alt = row["ALT"]
            require(isinstance(alleles, list) and len(alleles) > 1
                    and all(isinstance(a, str) and a for a in alleles)
                    and len(set(alleles)) == len(alleles) and alt in alleles[1:],
                    f"TSV line {reader.line_num}: invalid allele array or ALT")
            short_key = (alleles[0], alt)
            require(short_key not in canonical_keys, f"Duplicate REF/ALT at {locus}: {short_key}")
            canonical_keys.add(short_key)
            # Сравниваем по полному списку аллелей и конкретному ALT, сохраняя различия между строками MT.
            group[tuple(alleles), alt] = row
        yield locus, group


def compare(expected, actual, rank, ns, control=None):
    """Compare every ALT while holding only the current locus from each TSV."""
    fields = ["locus", "alleles", "ALT", "AC", "AN"]
    left = read_groups(expected, fields + ["called"], rank)
    right = read_groups(actual, fields + ["AF", "call_rate"], rank)
    counts = dict(loci=0, mt_row_keys=0, alt_keys=0, zero_AN_alt_keys=0)
    # zip_longest обнаружит лишний хвост любого из двух файлов.
    for a, b in zip_longest(left, right):
        require(a and b and a[0] == b[0],
                f"Locus mismatch: MT={a and a[0]} TSV={b and b[0]}")
        locus, wanted = a
        found = b[1]
        require(wanted.keys() == found.keys(), f"{locus}: ALT keys differ: {wanted.keys() ^ found.keys()}")
        counts["loci"] += 1
        counts["mt_row_keys"] += len({alleles for alleles, _ in wanted})
        for key, row in wanted.items():
            observed = found[key]
            ac, an = int(observed["AC"]), int(observed["AN"])
            require(0 <= ac <= an and (ac, an) == (int(row["AC"]), int(row["AN"])),
                    f"{locus} {key}: AC/AN mismatch: MT={row}, TSV={observed}")
            # Для AF делим AC на AN, для call rate — число вызовов на число всех образцов.
            ratios = {"AF": ac / an if an else None, "call_rate": int(row["called"]) / ns}
            for name, truth in ratios.items():
                value = observed[name]
                if truth is None:
                    require(value == MISSING_AF, f"{locus} {key}: AF must be missing for AN=0")
                else:
                    # Сравниваем со значением, округлённым до пяти значащих цифр при экспорте Hail.
                    rounded = f"{truth:.4e}"
                    numeric = float(value)
                    require(0 <= numeric <= 1 and numeric == float(rounded),
                            f"{locus} {key}: {name} expected {rounded}, got {value}")
            counts["zero_AN_alt_keys"] += an == 0
            counts["alt_keys"] += 1
            if control is not None and (locus, key) == ("chr1:10055", (("T", "C"), "C")):
                control.update(locus=locus, REF="T", ALT="C", AC=ac, AN=an,
                               called=int(row["called"]), AF=observed["AF"],
                               call_rate=observed["call_rate"])
    require(counts["alt_keys"] > 0, "No alternate alleles checked")
    return counts


def annotate_counts(hl, mt):
    """Recount allele copies and ploidy without call_stats or saved row statistics."""
    zeros = hl.range(0, hl.len(mt.alleles)).map(lambda _: hl.int64(0))
    # Считаем копии каждого аллеля из GT. Пропуски дают нули, AN складывается из плоидности вызовов.
    copies = hl.or_else(mt.GT.one_hot_alleles(hl.len(mt.alleles)).map(lambda count: hl.int64(count)), zeros)
    return mt.annotate_rows(
        ac=hl.or_else(hl.agg.array_sum(copies), zeros),
        an=hl.agg.sum(hl.or_else(mt.GT.ploidy, 0)),
        called=hl.agg.count_where(hl.is_defined(mt.GT)),
    )


def check_counting(hl):
    # Exercise the aggregation used on the cohort, including zero AN and haploid ALT.
    mt = hl.utils.range_matrix_table(2, 3)
    mt = mt.annotate_rows(alleles=["A", "C", "G"])
    calls = hl.array([hl.call(1, 2), hl.call(2), hl.missing(hl.tcall)])
    mt = mt.annotate_entries(GT=hl.or_missing(mt.row_idx == 0, calls[mt.col_idx]))
    rows = annotate_counts(hl, mt).rows().collect()
    result = [(r.ac, r.an, r.called) for r in rows]
    require(result == [([0, 1, 2], 3, 2), ([0, 0, 0], 0, 0)],
            f"Unexpected mixed-ploidy or missing GT counts: {result}")
    return {"mixed_ploidy": dict(AC=[0, 1, 2], AN=3, called=2),
            "all_missing": dict(AC=[0, 0, 0], AN=0, called=0)}


def check_samples(ids, name):
    require(len(ids) == len(SAMPLES) and set(ids) == SAMPLES, f"Unexpected {name} samples: {ids}")


def regional_exon_baseline(hl, ex, selected_tsv, bed, rg):
    # Sum entries directly, independently of the per-sample column summaries.
    genotypes = ex.aggregate_entries(hl.struct(
        het=hl.agg.count_where(ex.GT.is_het()),
        hom_alt=hl.agg.count_where(ex.GT.is_hom_var()),
    ))
    # Use observed ALT rows from the original TSV, not the MT allele counts.
    alts = hl.import_table(str(selected_tsv), types={"AC": hl.tint64})
    alts = alts.annotate(locus=hl.parse_locus(alts.locus, reference_genome=rg),
                         ref=hl.parse_json(alts.alleles, hl.tarray(hl.tstr))[0])
    alts = alts.filter((alts.AC > 0) & hl.is_defined(bed[alts.locus]))
    kinds = alts.aggregate(hl.struct(
        SNP=hl.agg.count_where(hl.is_snp(alts.ref, alts.ALT)),
        indel=hl.agg.count_where(hl.is_indel(alts.ref, alts.ALT)),
    ))
    return {**dict(genotypes), **dict(kinds)}


def audit(hl, inputs, mode, out, report):
    mt = hl.read_matrix_table(str(inputs["MT"]))
    vds = hl.vds.read_vds(str(inputs["VDS"]))
    rg = mt.locus.dtype.reference_genome
    actual_tsv = inputs["frequencies"]
    if mode == "regional":
        region = hl.Interval(hl.Locus(REGION_CONTIG, REGION_START, rg),
                             hl.Locus(REGION_CONTIG, REGION_END, rg),
                             includes_start=True, includes_end=True)
        report["interval"] = dict(contig=REGION_CONTIG, start=REGION_START, end=REGION_END,
                                  coordinates="1-based inclusive")
        mt = hl.filter_intervals(mt, [region])
        vds = hl.vds.filter_intervals(vds, hl.literal([region]), split_reference_blocks=True)
        actual_tsv = out / "actual.region.tsv"
        extraction = extract_region(inputs["frequencies"], actual_tsv, rg.lengths)
        report["sha256"]["frequencies"] = extraction["source_sha256"]
        report["regional_tsv"] = dict(path=str(actual_tsv), **extraction)
    var = vds.variant_data
    ids = mt.s.collect()
    check_samples(ids, "MT")
    check_samples(var.s.collect(), "VDS variant_data")
    check_samples(vds.reference_data.s.collect(), "VDS reference_data")
    require(rg.name == REFERENCE and mt.row_key.dtype == var.row_key.dtype
            and tuple(mt.row_key.dtype.fields) == ("locus", "alleles"), "Unexpected MT/VDS reference or row key")
    report["counting_controls"] = check_counting(hl)

    locus = hl.Locus("chr1", 10611, rg)
    site = hl.Interval(locus, locus, includes_start=True, includes_end=True)
    example = hl.filter_intervals(mt, [site]).entries().collect()
    selected = [r for r in example if r.alleles == ["C", "G"]]
    check_samples([r.s for r in selected], "chr1:10611 C>G")
    genotypes = {r.s: str(r.GT) for r in selected}
    require(genotypes == {"HG002": "1/1", "HG003": "1/1", "HG004": "0/1"},
            f"Unexpected chr1:10611 C>G calls: {genotypes}")
    nrows = mt.count_rows()
    require(nrows > 0 and (mode != "full" or nrows == FULL_ROWS), f"Unexpected {mode} MT rows: {nrows}")
    report["MT"] = dict(rows=nrows, samples=ids, reference=rg.name, chr1_10611_C_G=genotypes)

    variant_rows = var.rows().select(in_vds=True)
    vds_nrows = variant_rows.count()
    require(vds_nrows == nrows, f"VDS/MT row counts differ: {vds_nrows} vs {nrows}")
    # DP считаем по вариантным записям VDS. В отчёте различаем пропуск DP и отсутствие самой записи.
    depth_rows = var.annotate_cols(present=hl.agg.count(), dp=hl.agg.stats(var.DP)).cols()
    depth = {}
    for row in depth_rows.select("present", "dp").collect():
        stats = dict(row.dp)
        require(0 < stats["n"] <= row.present <= vds_nrows and stats["min"] >= 0
                and math.isclose(stats["sum"], stats["mean"] * stats["n"]),
                f"Invalid DP summary for {row.s}: {stats}")
        depth[row.s] = dict(**stats, present_entries=row.present,
                           missing_DP_in_present_entries=row.present - stats["n"],
                           absent_entries=vds_nrows - row.present)
    report["DP_defined_variant_data_entries_only"] = depth

    # Include filtered slots in the fixed per-sample/per-variant denominator.
    mt = mt.unfilter_entries()
    bed = hl.import_bed(str(inputs["BED"]), reference_genome=rg)
    ex = mt.filter_rows(hl.is_defined(bed[mt.locus]))
    # На экзонах отдельно считаем диплоидные hom-alt и гаплоидные ALT, которые входят в is_hom_var.
    columns = ex.annotate_cols(
        called=hl.agg.count_where(hl.is_defined(ex.GT)),
        het=hl.agg.count_where(ex.GT.is_het()),
        diploid_hom_alt=hl.agg.count_where(ex.GT.is_diploid() & ex.GT.is_hom_var()),
        haploid_alt=hl.agg.count_where(ex.GT.is_haploid() & ex.GT.is_non_ref()),
        pipeline_hom_alt=hl.agg.count_where(ex.GT.is_hom_var()),
    ).cols()
    by_sample = {}
    for row in columns.select("called", "het", "diploid_hom_alt", "haploid_alt", "pipeline_hom_alt").collect():
        require(row.pipeline_hom_alt == row.diploid_hom_alt + row.haploid_alt
                and row.het + row.pipeline_hom_alt <= row.called,
                f"Unexpected exonic GT classification for {row.s}: {row}")
        by_sample[row.s] = dict(called=row.called, het=row.het, hom_alt=row.pipeline_hom_alt,
                                diploid_hom_alt=row.diploid_hom_alt, haploid_alt=row.haploid_alt)

    qc = mt.annotate_cols(called=hl.agg.count_where(hl.is_defined(mt.GT)),
                          gq=hl.agg.stats(mt.GQ)).cols()
    report["sample_qc"] = {
        r.s: dict(called=r.called, missing=nrows - r.called, call_rate=r.called / nrows, GQ=dict(r.gq))
        for r in qc.select("called", "gq").collect()
    }

    rows = annotate_counts(hl, mt).rows()
    rows = rows.annotate(exonic=hl.is_defined(bed[rows.locus]),
                         in_vds=hl.is_defined(variant_rows[rows.key]))
    # Проверяем, сколько строк проходит фильтр KING. Само родство здесь не пересчитываем.
    is_king = hl.literal(AUTOSOMES).contains(rows.locus.contig) & (hl.len(rows.alleles) == 2)
    is_king = hl.if_else(is_king, hl.is_snp(rows.alleles[0], rows.alleles[1])
                        & (rows.called == len(ids)) & hl.all(lambda count: count > 0, rows.ac), False)
    alt_indices = hl.range(1, hl.len(rows.alleles))
    snps = hl.sum(alt_indices.map(lambda i: hl.int64(
        (rows.ac[i] > 0) & hl.is_snp(rows.alleles[0], rows.alleles[i]))))
    indels = hl.sum(alt_indices.map(lambda i: hl.int64(
        (rows.ac[i] > 0) & hl.is_indel(rows.alleles[0], rows.alleles[i]))))
    summary = rows.aggregate(hl.struct(
        contigs=hl.agg.collect_as_set(rows.locus.contig),
        max_pos=hl.agg.max(rows.locus.position),
        invalid_counts=hl.agg.count_where(hl.or_else(
            (hl.len(rows.alleles) < 2) | (hl.len(rows.ac) != hl.len(rows.alleles))
            | (hl.sum(rows.ac) != rows.an), True)),
        missing_vds_keys=hl.agg.count_where(~rows.in_vds),
        alt_keys=hl.agg.sum(hl.len(rows.alleles) - 1),
        exonic_rows=hl.agg.count_where(rows.exonic),
        SNP=hl.agg.filter(rows.exonic, hl.agg.sum(snps)),
        indel=hl.agg.filter(rows.exonic, hl.agg.sum(indels)),
        king_rows=hl.agg.count_where(is_king),
    ))
    # Число строк уже сверено. Теперь проверяем совпадение ключей вариантов и согласованность AC с AN.
    require(summary.invalid_counts == 0 and summary.missing_vds_keys == 0,
            f"Invalid MT rows or missing VDS keys: {summary}")
    if mode == "full":
        require(summary.contigs == FULL_CONTIGS and summary.king_rows == FULL_KING_ROWS,
                f"Unexpected full contigs or KING input size: {summary}")
    else:
        require(summary.contigs == {"chr1"} and summary.max_pos <= 1_000_000, "Unexpected pilot scope")
    report["MT"]["contigs"] = [c for c in rg.contigs if c in summary.contigs]
    report["MT"]["matched_VDS_variant_rows"] = vds_nrows
    report["KING_input"] = dict(rows_before=nrows, rows_after=summary.king_rows,
                               filter="chr1–chr22, biallelic SNP, three defined GTs, AC_REF and AC_ALT > 0")

    totals = {key: sum(row[key] for row in by_sample.values())
              for key in ("het", "hom_alt", "diploid_hom_alt", "haploid_alt")}
    totals.update(SNP=summary.SNP, indel=summary.indel)
    report["exons"] = dict(rows_before=nrows, rows_after=summary.exonic_rows, by_sample=by_sample,
                           totals=totals, rule="VCF POS in BED",
                           hom_alt_definition="pipeline is_hom_var: diploid hom-alt plus haploid ALT")
    if mode != "regional":
        saved = json.loads(inputs["exon_counts"].read_text())
        report["exons"]["original"] = saved
        require(all(type(saved.get(k)) is int and totals[k] == saved[k]
                    for k in ("het", "hom_alt", "SNP", "indel")),
                f"Exon totals mismatch: {totals} vs {saved}")

    # Выгружаем пересчитанные AC, AN и число вызовов по каждому ALT для сверки с сохранённым TSV.
    checked = rows.select(i=alt_indices, ac=rows.ac, an=rows.an, called=rows.called).explode("i")
    scratch = out / "expected.tsv"
    checked.select(ALT=checked.alleles[checked.i], AC=checked.ac[checked.i],
                   AN=checked.an, called=checked.called).export(str(scratch))
    control = {} if mode == "regional" else None
    with scratch.open() as expected, actual_tsv.open() as actual:
        comparison = compare(expected, actual, {c: i for i, c in enumerate(rg.contigs)}, len(ids), control)
    require(comparison["mt_row_keys"] == nrows and comparison["alt_keys"] == summary.alt_keys,
            f"Incomplete TSV comparison: {comparison}")
    report["frequency_comparison"] = dict(**comparison, expected_alt_keys=summary.alt_keys,
                                          rounding="five significant digits", missing_AF=MISSING_AF)
    if mode == "regional":
        require(control, "Required chr1:10055 T>C control was not compared")
        require(comparison["alt_keys"] == extraction["rows_selected"], "Incomplete regional extraction comparison")
        report["frequency_comparison"]["chr1_10055_T_C"] = control
        baseline = regional_exon_baseline(hl, ex, actual_tsv, bed, rg)
        report["exons"]["regional_baseline"] = baseline
        require(all(totals[k] == value for k, value in baseline.items()),
                f"Regional exon mismatch: {totals} vs {baseline}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("pilot", "regional", "full"))
    parser.add_argument("--source", required=True, type=Path, help="directory containing saved cohort outputs")
    parser.add_argument("--bed", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="new directory outside the source/annotation")
    args = parser.parse_args()
    job = os.environ.get("SLURM_JOB_ID")
    if not job:
        parser.error("Run the genome audit only in an explicitly approved Slurm allocation")
    src, bed, out = [p.resolve() for p in (args.source, args.bed, args.out)]
    if args.mode == "regional" and src.name != "full":
        parser.error("The fixed regional pilot must read the saved full cohort")
    inputs = {"MT": (src / "cohort.mt").resolve(), "VDS": (src / "cohort.vds").resolve(), "BED": bed,
              "frequencies": (src / "frequencies.tsv").resolve(),
              "exon_counts": (src / "exon_counts.json").resolve()}
    # Вывод направляем в новый каталог за пределами входных данных.
    if any(out.is_relative_to(p) for p in [src, bed.parent, *inputs.values()]):
        parser.error("Output must be outside inputs")
    out.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", mode=args.mode, source=str(src), job=job,
                  code_sha256=sha256(Path(__file__)),
                  inputs={key: str(path) for key, path in inputs.items()})
    try:
        metadata = {"MT": inputs["MT"], "VDS_variant_data": inputs["VDS"] / "variant_data",
                    "VDS_reference_data": inputs["VDS"] / "reference_data"}
        for path in metadata.values():
            require((path / "_SUCCESS").is_file(), f"Missing completion marker: {path}")
        report["sha256"] = {key: sha256(path / "metadata.json.gz") for key, path in metadata.items()}
        to_hash = ("BED", "exon_counts") if args.mode == "regional" else ("BED", "frequencies", "exon_counts")
        report["sha256"].update({key: sha256(inputs[key]) for key in to_hash})
        require(report["sha256"]["BED"] == BED_SHA256, "BED differs from the accepted exon annotation")

        import hail as hl

        report["hail"] = hl.__version__
        hl.init(master=f"local[{int(os.environ['SLURM_CPUS_PER_TASK'])}]",
                tmp_dir=str(out / "tmp"), log=str(out / "hail.log"))
        try:
            audit(hl, inputs, args.mode, out, report)
        finally:
            hl.stop()
        report["status"] = "PASS"
    except Exception as error:
        report["error"] = repr(error)
        raise
    finally:
        # Даже при ошибке сохраняем в отчёте причину и результаты уже выполненных проверок.
        (out / "audit.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        print(report["status"], out / "audit.json", file=sys.stderr)


if __name__ == "__main__":
    main()
