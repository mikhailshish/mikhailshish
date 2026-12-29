"""Convert CNVpytor 1.3.2's two native exports to the registry contract."""

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pysam

TSV_HEADER = (
    "sample_key",
    "assembly",
    "chrom",
    "start",
    "end",
    "cnv_type",
    "size_bp",
    "rd_ratio",
    "bin_size",
    "caller_metrics_json",
)
TYPES = {"deletion": "DEL", "duplication": "DUP"}
METRIC_NAMES = ("e_value_1", "e_value_2", "e_value_3", "e_value_4", "Q0", "pN", "dG")


@dataclass(frozen=True)
class Call:
    chrom: str
    first: int
    last: int
    raw_end: int
    cnv_type: str
    rd_ratio: float
    metrics: dict

    @property
    def native_key(self) -> tuple[str, int, int, str]:
        # CNVpytor 1.3.2's CreateVCF maps a call beginning at 1 to POS=2.
        return self.chrom, max(2, self.first), self.raw_end, self.cnv_type


def native_integer(value: str, maximum: int) -> int:
    # CNVpytor can serialize integral coordinates as "1.0" when its call array is floating-point.
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"invalid CNVpytor integer: {value!r}") from error
    if not number.is_finite() or not 1 <= number <= maximum or number != number.to_integral_value():
        raise ValueError(f"invalid CNVpytor integer: {value!r}")
    return int(number)


def native_calls(path: Path, lengths: dict[str, int], bin_size: int) -> list[Call]:
    calls: list[Call] = []
    with path.open(newline="") as source:
        for number, row in enumerate(csv.reader(source, delimiter="\t"), 1):
            try:
                sample, caller, kind, chrom, start, end, size, rd, *values = row
                if not sample or caller != "rd_mean_shift" or len(values) != len(METRIC_NAMES):
                    raise ValueError("unexpected CNVpytor TSV fields")
                length = lengths[chrom]
                # The pinned caller starts with len // 100 + 1 RD bins. For larger bins,
                # calculate_histograms pads even an exactly divisible array by one group.
                rd_bins = length // 100 + 1
                groups = rd_bins if bin_size == 100 else rd_bins // (bin_size // 100) + 1
                padded_end = groups * bin_size
                first = native_integer(start, length)
                raw_end = native_integer(end, padded_end)
                raw_size = native_integer(size, padded_end)
                if first > raw_end or raw_size != raw_end - first + 1:
                    raise ValueError("invalid CNVpytor call interval")
                ratio = float(rd)
                if not math.isfinite(ratio) or ratio < 0:
                    raise ValueError("invalid CNVpytor read-depth ratio")
                metrics = {}
                for name, text in zip(METRIC_NAMES, values, strict=True):
                    value = float(text)
                    # The original TSV retains the caller's exact NaN/Inf spelling.
                    metrics[name] = value if math.isfinite(value) else None
                if raw_end > length:
                    metrics["caller_end"] = raw_end
                    metrics["caller_size_bp"] = raw_size
                calls.append(
                    Call(chrom, first, min(raw_end, length), raw_end, TYPES[kind], ratio, metrics)
                )
            except (KeyError, ValueError) as error:
                raise ValueError(f"{path.name} row {number}: {error}") from error
    return calls


def normalize_exports(directory: Path, run: dict, lengths: dict[str, int]) -> int:
    calls = native_calls(directory / "raw.tsv", lengths, run["bin_size"])
    with pysam.VariantFile(str(directory / "raw.vcf")) as variants:
        if calls and len(variants.header.samples) != 1:
            raise ValueError("CNVpytor VCF must have one sample for a nonempty call set")
        exported = Counter((r.contig, r.pos, r.stop, str(r.info["SVTYPE"])) for r in variants)
    if exported != Counter(call.native_key for call in calls):
        raise ValueError("CNVpytor TSV and VCF calls disagree")
    rank = {chrom: index for index, chrom in enumerate(lengths)}
    calls.sort(key=lambda c: (rank[c.chrom], c.first, c.last, c.cnv_type))
    keys = {(call.chrom, call.first, call.last, call.cnv_type) for call in calls}
    if len(keys) != len(calls):
        raise ValueError("Multiple CNVpytor calls normalize to the same interval and type")
    write_tsv(directory / "calls.tsv", calls, run)
    write_vcf(directory / "calls.vcf", calls, run, lengths)
    return len(calls)


def write_tsv(path: Path, calls: list[Call], run: dict) -> None:
    with path.open("w", newline="") as target:
        rows = csv.writer(target, delimiter="\t", lineterminator="\n")
        rows.writerow(TSV_HEADER)
        for call in calls:
            rows.writerow(
                [
                    run["sample_code"],
                    run["assembly"],
                    call.chrom,
                    call.first,
                    call.last,
                    call.cnv_type,
                    call.last - call.first + 1,
                    call.rd_ratio,
                    run["bin_size"],
                    json.dumps(
                        call.metrics, sort_keys=True, separators=(",", ":"), allow_nan=False
                    ),
                ]
            )


def write_vcf(path: Path, calls: list[Call], run: dict, lengths: dict[str, int]) -> None:
    header = pysam.VariantHeader()
    header.add_meta("source", "CNVpytor-1.3.2-hw12")
    header.add_meta("reference", run["assembly"])
    header.add_line('##ALT=<ID=DEL,Description="Deletion">')
    header.add_line('##ALT=<ID=DUP,Description="Duplication">')
    header.add_line('##INFO=<ID=END,Number=1,Type=Integer,Description="Last affected base">')
    header.add_line('##INFO=<ID=SVTYPE,Number=1,Type=String,Description="Structural variant type">')
    header.add_line('##INFO=<ID=SVLEN,Number=1,Type=Integer,Description="Change in size">')
    header.add_line(
        '##INFO=<ID=CNV_START,Number=1,Type=Integer,Description="First affected base, 1-based">'
    )
    header.add_line('##INFO=<ID=IMPRECISE,Number=0,Type=Flag,Description="Read-depth boundaries">')
    header.add_line('##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype not estimated">')
    for chrom, length in lengths.items():
        header.contigs.add(chrom, length=length)
    header.add_sample(run["sample_code"])
    with (
        pysam.FastaFile(run["reference"]) as reference,
        pysam.VariantFile(str(path), "w", header=header) as vcf,
    ):
        for call in calls:
            anchor = max(1, call.first - 1)
            base = reference.fetch(call.chrom, anchor - 1, anchor).upper()
            if base not in {"A", "C", "G", "T", "N"}:
                raise ValueError(f"Invalid reference base at {call.chrom}:{anchor}")
            size = call.last - call.first + 1
            record = vcf.new_record(
                contig=call.chrom,
                start=anchor - 1,
                stop=call.last,
                alleles=(base, f"<{call.cnv_type}>"),
                info={
                    "SVTYPE": call.cnv_type,
                    "SVLEN": -size if call.cnv_type == "DEL" else size,
                    "CNV_START": call.first,
                    "IMPRECISE": True,
                },
            )
            record.samples[run["sample_code"]]["GT"] = (None, None)
            vcf.write(record)
