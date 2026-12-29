"""Validate and import the normalized CNV TSV published by the Airflow pipeline."""

import csv
import hashlib
import io
import json
import math
import re
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Q

from .models import CNVAnalysis, CNVCall, Job, JobFile, Library, Pipeline, Sample

# Canonical GRCh38 chromosomes in display order.
# https://hgdownload.soe.ucsc.edu/goldenPath/hg38/bigZips/hg38.chrom.sizes
GRCH38_LENGTHS = {
    "chr1": 248956422,
    "chr2": 242193529,
    "chr3": 198295559,
    "chr4": 190214555,
    "chr5": 181538259,
    "chr6": 170805979,
    "chr7": 159345973,
    "chr8": 145138636,
    "chr9": 138394717,
    "chr10": 133797422,
    "chr11": 135086622,
    "chr12": 133275309,
    "chr13": 114364328,
    "chr14": 107043718,
    "chr15": 101991189,
    "chr16": 90338345,
    "chr17": 83257441,
    "chr18": 80373285,
    "chr19": 58617616,
    "chr20": 64444167,
    "chr21": 46709983,
    "chr22": 50818468,
    "chrX": 156040895,
    "chrY": 57227415,
    "chrM": 16569,
}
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
SLUG_RE = re.compile(r"[A-Za-z0-9_-]+")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


class InvalidCNV(ValueError):
    pass


class CNVConflict(ValueError):
    pass


@dataclass(frozen=True)
class ImportMetadata:
    project_code: str
    participant_code: str
    sample_code: str
    analysis_key: str
    assembly: str
    scope: str
    bin_size: int
    caller_version: str
    parameters: dict
    tsv_sha256: str
    vcf_sha256: str
    record_count: int
    fingerprint: str
    schema_version: int

    @classmethod
    def parse(cls, raw: object) -> "ImportMetadata":
        if not isinstance(raw, dict):
            raise InvalidCNV("metadata must be a JSON object")

        def string(field: str, max_length: int, pattern: re.Pattern | None = None) -> str:
            value = raw.get(field)
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > max_length
                or "\0" in value
                or (pattern and not pattern.fullmatch(value))
            ):
                raise InvalidCNV(f"metadata.{field} is invalid")
            try:
                value.encode()
            except UnicodeEncodeError as error:
                raise InvalidCNV(f"metadata.{field} is invalid UTF-8") from error
            return value

        def integer(field: str, minimum: int, maximum: int) -> int:
            value = raw.get(field)
            if type(value) is not int or not minimum <= value <= maximum:
                raise InvalidCNV(f"metadata.{field} is invalid")
            return value

        if raw.get("assembly") != "GRCh38":
            raise InvalidCNV("metadata.assembly must be GRCh38")
        return cls(
            project_code=string("project_code", 50, SLUG_RE),
            participant_code=string("participant_code", 50, SLUG_RE),
            sample_code=string("sample_code", 50, SLUG_RE),
            analysis_key=string("analysis_key", 120, SLUG_RE),
            assembly="GRCh38",
            scope=string("scope", 200),
            bin_size=integer("bin_size", 1, 2147483647),
            caller_version=string("caller_version", 64),
            parameters=json_object(raw.get("parameters"), "metadata.parameters"),
            tsv_sha256=string("tsv_sha256", 64, SHA256_RE),
            vcf_sha256=string("vcf_sha256", 64, SHA256_RE),
            record_count=integer("record_count", 0, 2147483647),
            fingerprint=string("fingerprint", 64, SHA256_RE),
            schema_version=integer("schema_version", 1, 1),
        )


def json_object(value: object, field: str) -> dict:
    if not isinstance(value, dict):
        raise InvalidCNV(f"{field} must be a JSON object")
    # PostgreSQL JSONB rejects NUL and non-finite numbers.
    todo = [value]
    while todo:
        item = todo.pop()
        if isinstance(item, dict):
            todo.extend(item.keys())
            todo.extend(item.values())
        elif isinstance(item, list):
            todo.extend(item)
        elif isinstance(item, str) and "\0" in item:
            raise InvalidCNV(f"{field} contains a NUL character")
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, RecursionError) as error:
        raise InvalidCNV(f"{field} contains invalid JSON values") from error
    return value


def parse_calls(tsv: str, metadata: ImportMetadata) -> list[CNVCall]:
    if hashlib.sha256(tsv.encode("utf-8")).hexdigest() != metadata.tsv_sha256:
        raise InvalidCNV("metadata.tsv_sha256 does not match the TSV")
    rows = csv.reader(io.StringIO(tsv, newline=""), delimiter="\t", strict=True)
    calls: list[CNVCall] = []
    seen: set[tuple[str, int, int, str]] = set()
    try:
        if tuple(next(rows, ())) != TSV_HEADER:
            raise InvalidCNV("Row 1: unexpected TSV header")
        for row in rows:
            try:
                call = parse_call(row, metadata)
                identity = (call.chrom, call.start, call.end, call.cnv_type)
                if identity in seen:
                    raise InvalidCNV("duplicate call")
            except InvalidCNV as error:
                raise InvalidCNV(f"Row {rows.line_num}: {error}") from error
            seen.add(identity)  # ty: ignore[invalid-argument-type]
            calls.append(call)
    except csv.Error as error:
        raise InvalidCNV(f"Row {rows.line_num}: malformed TSV") from error
    if len(calls) != metadata.record_count:
        raise InvalidCNV("metadata.record_count does not match the TSV")
    return calls


def parse_call(row: list[str], metadata: ImportMetadata) -> CNVCall:
    if len(row) != len(TSV_HEADER):
        raise InvalidCNV(f"expected {len(TSV_HEADER)} columns")
    sample, assembly, chrom, start, end, cnv_type, size, ratio, bin_size, metrics = row
    if (sample, assembly) != (metadata.sample_code, metadata.assembly):
        raise InvalidCNV("sample_key or assembly does not match metadata")
    if chrom not in GRCH38_LENGTHS:
        raise InvalidCNV("chrom is not a canonical GRCh38 chromosome")
    if cnv_type not in CNVCall.Type.values:
        raise InvalidCNV("cnv_type must be DEL or DUP")
    try:
        first, last, length, width = map(int, (start, end, size, bin_size))
        rd_ratio = float(ratio)
    except ValueError as error:
        raise InvalidCNV("invalid coordinate, size, bin_size or rd_ratio") from error
    if not 1 <= first <= last <= GRCH38_LENGTHS[chrom] or length != last - first + 1:
        raise InvalidCNV("start, end or size_bp is outside the coordinate contract")
    if width != metadata.bin_size or not math.isfinite(rd_ratio) or rd_ratio < 0:
        raise InvalidCNV("invalid bin_size or rd_ratio")
    try:
        parsed_metrics = json.loads(metrics)
    except (ValueError, RecursionError) as error:
        raise InvalidCNV("caller_metrics_json is invalid JSON") from error
    return CNVCall(
        chrom=chrom,
        start=first,
        end=last,
        cnv_type=cnv_type,
        rd_ratio=rd_ratio,
        metrics=json_object(parsed_metrics, "caller_metrics_json"),
    )


def analysis_fields(metadata: ImportMetadata) -> dict:
    return {
        "assembly": metadata.assembly,
        "scope": metadata.scope,
        "bin_size": metadata.bin_size,
        "caller_version": metadata.caller_version,
        "parameters": metadata.parameters,
        "parameters_sha256": hashlib.sha256(
            json.dumps(metadata.parameters, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "fingerprint": metadata.fingerprint,
        "schema_version": metadata.schema_version,
        "tsv_sha256": metadata.tsv_sha256,
        "vcf_sha256": metadata.vcf_sha256,
        "record_count": metadata.record_count,
    }


def previous_import(sample: Sample, metadata: ImportMetadata) -> CNVAnalysis | None:
    matches = list(
        Job.objects.select_related("cnv_analysis").filter(
            Q(key=metadata.analysis_key) | Q(cnv_analysis__fingerprint=metadata.fingerprint)
        )
    )
    if not matches:
        return None
    if len(matches) == 1 and hasattr(matches[0], "cnv_analysis"):
        job = matches[0]
        analysis = job.cnv_analysis
        if (
            job.key == metadata.analysis_key
            and job.sample_id == sample.pk
            and all(
                getattr(analysis, key) == value
                for key, value in analysis_fields(metadata).items()
                if key != "parameters"
            )
        ):
            return analysis
    raise CNVConflict("analysis_key or fingerprint is already assigned to another import")


def import_analysis(metadata: ImportMetadata, tsv: str) -> tuple[CNVAnalysis, bool]:
    calls = parse_calls(tsv, metadata)
    sample = Sample.objects.get(
        code=metadata.sample_code,
        participant__code=metadata.participant_code,
        participant__project__code=metadata.project_code,
    )
    existing = previous_import(sample, metadata)
    if existing is not None:
        return existing, False
    try:
        with transaction.atomic():
            return create_analysis(sample, metadata, calls), True
    except IntegrityError:
        # A concurrent importer can win a uniqueness race. Re-read after the savepoint rolled back.
        existing = previous_import(sample, metadata)
        if existing is not None:
            return existing, False
        raise


def create_analysis(sample: Sample, metadata: ImportMetadata, calls: list[CNVCall]) -> CNVAnalysis:
    pipeline, _ = Pipeline.objects.get_or_create(name="CNVpytor", version=metadata.caller_version)
    job = Job.objects.create(
        key=metadata.analysis_key, sample=sample, pipeline=pipeline, genotype_limit=0
    )
    bam = metadata.parameters.get("input_bam")
    if isinstance(bam, str):
        libraries = Library.objects.filter(sample=sample, files__path=bam, files__role="bam")
        job.libraries.add(*libraries.distinct())
    analysis = CNVAnalysis.objects.create(job=job, **analysis_fields(metadata))
    for call in calls:
        call.analysis = analysis
    CNVCall.objects.bulk_create(calls, batch_size=1000)
    # The API records logical artifact locations. It receives no filesystem access to worker files.
    JobFile.objects.bulk_create(
        [
            JobFile(
                job=job,
                role=role,
                path=f"cnv/{metadata.fingerprint}/calls.{suffix}",
                identity=f"sha256:{digest}",
            )
            for role, suffix, digest in (
                ("cnv-tsv", "tsv", metadata.tsv_sha256),
                ("cnv-vcf", "vcf", metadata.vcf_sha256),
            )
        ]
    )
    return analysis
