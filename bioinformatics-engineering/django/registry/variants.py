from collections import Counter
from dataclasses import dataclass
from typing import Any

from .traits import MARKERS, Marker

GRCH38_LENGTHS = {"chr2": 242_193_529, "chr16": 90_338_345}
BASES = set("ACGT")
SYMBOLIC_NONREF = {"<*>", "<NON_REF>"}
MIN_GQ = 20
MIN_DEPTH = 8


@dataclass(frozen=True)
class Call:
    contig: str
    pos: int
    ref: str
    bases: tuple[str, ...]
    phased: bool


@dataclass(frozen=True)
class Evidence:
    role: str | None
    data: dict[str, Any]
    reason: str = ""

    def usable_call(self, marker: Marker) -> Call | None:
        if self.reason:
            return None
        return Call(
            marker.contig, marker.pos, marker.ref, tuple(self.data["bases"]), self.data["phased"]
        )


# Приводим известные алиасы хромосом к одному виду, сохраняя имена других контигов.
def canonical_contig(name: str) -> str:
    alias = name if name.startswith("chr") else f"chr{name}"
    if alias == "chrMT":
        return "chrM"
    if alias in {f"chr{i}" for i in range(1, 23)} | {"chrX", "chrY", "chrM"}:
        return alias
    return name


def mapped_contigs(names) -> dict[str, str]:
    result = {}
    for name in names:
        key = canonical_contig(name)
        # Два имени для одной хромосомы сделали бы индексный запрос неоднозначным.
        if key in result:
            raise ValueError(f"Неоднозначный алиас контига {key}")
        result[key] = name
    return result


def verify_inputs(vcf, gvcf, reference, sample: str):
    reference_contigs = mapped_contigs(reference.references)
    mapped = {}
    for role, reader in (("vcf", vcf), ("gvcf", gvcf)):
        if list(reader.header.samples) != [sample]:
            raise ValueError(f"{role}: в заголовке ожидается только образец {sample}")
        names = mapped_contigs(reader.header.contigs)
        for marker in MARKERS:
            contig = marker.contig
            if contig not in names or contig not in reference_contigs:
                raise ValueError(f"{role}: отсутствует {contig}")
            # Проверяем длины целевых хромосом по заголовку вариантов и индексу FASTA.
            expected = GRCH38_LENGTHS[contig]
            if (
                reader.header.contigs[names[contig]].length != expected
                or reference.get_reference_length(reference_contigs[contig]) != expected
            ):
                raise ValueError(f"{role}: длина {contig} не соответствует GRCh38")
            # Проверяет доступность индекса независимо от наличия вызова.
            next(reader.fetch(names[contig], marker.pos - 1, marker.pos), None)
        mapped[role] = names
    return mapped, reference_contigs


def diploid_genotype(record, sample: str) -> tuple[int, int] | None:
    gt = record.samples[sample].get("GT")
    if (
        gt is None
        or len(gt) != 2
        or any(index is None or index < 0 or index >= len(record.alleles) for index in gt)
    ):
        return None
    return gt[0], gt[1]


def selected_calls(
    reader, sample: str, limit: int, skips: Counter, excluded: set[tuple[str, int]]
) -> list[Call]:
    if limit == 0:
        return []
    selected = []
    group = []
    position = None
    for record in reader:
        if (canonical_contig(record.contig), record.pos) in excluded:
            skips["marker_excluded"] += 1
            continue
        key = record.contig, record.pos
        # Собираем все записи позиции вместе, чтобы исключать неоднозначные вызовы.
        if key != position and group:
            append_candidate(group, sample, selected, skips)
            if len(selected) == limit:
                return selected
            group = []
        group.append(record)
        position = key
    if group:
        append_candidate(group, sample, selected, skips)
    return selected


def append_candidate(group, sample: str, selected: list[Call], skips: Counter):
    record = group[0]
    if len(group) != 1:
        skips["ambiguous_position"] += len(group)
        return
    if not record.alts or len(record.alts) != 1 or not set(record.alleles) <= BASES:
        skips["not_biallelic_snp"] += 1
        return
    if set(record.filter) != {"PASS"}:
        skips["filtered"] += 1
        return
    gt = diploid_genotype(record, sample)
    if gt is None or gt == (0, 0):
        skips["missing_or_reference"] += 1
        return
    selected.append(
        Call(
            canonical_contig(record.contig),
            record.pos,
            record.ref,
            tuple(record.alleles[index] for index in gt),
            record.samples[sample].phased,
        )
    )


def marker_evidence(vcf, gvcf, reference, names, sample: str, marker: Marker) -> Evidence:
    contigs, reference_contigs = names
    # Позиция VCF имеет отсчёт от 1. В pysam одна буква читается как [POS - 1, POS).
    target = marker.pos - 1
    ref = reference.fetch(reference_contigs[marker.contig], target, target + 1).upper()
    if ref != marker.ref:
        return Evidence(
            "reference", {"ref": ref}, "Целевое основание FASTA отличается от ожидаемого"
        )
    # К gVCF обращаемся только при отсутствии записи, перекрывающей маркер в VCF.
    for role, reader in (("vcf", vcf), ("gvcf", gvcf)):
        records = list(reader.fetch(contigs[role][marker.contig], target, target + 1))
        if len(records) > 1:
            return Evidence(role, {"records": len(records)}, "Несколько записей перекрывают маркер")
        if records:
            record = records[0]
            start_ref = reference.fetch(
                reference_contigs[marker.contig], record.start, record.start + 1
            ).upper()
            return assess_record(role, record, sample, marker, start_ref)
    return Evidence(None, {}, "В VCF и gVCF нет записи или покрывающего блока")


def assess_record(role: str, record, sample: str, marker: Marker, start_ref: str) -> Evidence:
    call = record.samples[sample]
    gt = diploid_genotype(record, sample)
    alts = set(record.alts or ())
    block = role == "gvcf" and bool(alts) and alts <= SYMBOLIC_NONREF
    depth_name = "MIN_DP" if block and call.get("MIN_DP") is not None else "DP"
    depth = call.get(depth_name)
    gq = call.get("GQ")
    data = {
        "type": "Референсный блок" if block else "Вызов",
        "pos": record.pos,
        "end": record.stop,
        "record_ref": record.ref,
        "gt": list(call.get("GT") or ()),
        "phased": call.phased,
        "gq": gq,
        "depth": depth,
        "depth_field": depth_name,
        "filter": list(record.filter),
    }
    # Границы gVCF-блока включены. REF блока относится к его началу.
    if block:
        if gt != (0, 0) or not record.pos <= marker.pos <= record.stop:
            return Evidence(role, data, "Блок не подтверждает референсный генотип маркера")
        if record.ref != start_ref:
            return Evidence(role, data, "REF начала блока отличается от FASTA")
        # Для целевой позиции используем REF маркера, уже проверенный по FASTA.
        bases = (marker.ref, marker.ref)
    else:
        if record.pos != marker.pos:
            return Evidence(role, data, "Маркер перекрыт другой записью")
        if record.ref != marker.ref or alts - ({marker.alt} | SYMBOLIC_NONREF):
            return Evidence(role, data, "REF или ALT отличается от ожидаемого")
        if gt is None:
            return Evidence(role, data, "Отсутствует полный диплоидный GT")
        bases = tuple(record.alleles[index] for index in gt)
        if set(bases) - {marker.ref, marker.alt}:
            return Evidence(role, data, "GT содержит неожиданный аллель")
    data["bases"] = list(bases)
    # Точный вызов требует PASS. У референсного блока FILTER может быть пустым.
    filters = set(record.filter)
    if filters != {"PASS"} and (not block or filters):
        return Evidence(role, data, "Запись не прошла FILTER")
    if not isinstance(gq, int) or gq < MIN_GQ or not isinstance(depth, int) or depth < MIN_DEPTH:
        return Evidence(role, data, "Недостаточные или отсутствующие GQ/глубина")
    return Evidence(role, data)
