"""Check input identity and publish completed outputs on a shared filesystem."""

import csv
import fcntl
import json
import logging
import math
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from uuid import uuid4

import pysam

from . import config
from .export import TSV_HEADER, normalize_exports

BAM_FILES = ("aligned.bam", "aligned.bam.bai")
CNV_FILES = ("calls.tsv", "calls.vcf", "raw.tsv", "raw.vcf")
BWA_SUFFIXES = ("amb", "ann", "bwt", "pac", "sa")
LOGGER = logging.getLogger(__name__)


def require_file(path: Path) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty file: {path}")
    with path.open("rb") as source:
        source.read(1)


def file_identity(path: Path) -> dict:
    require_file(path)
    stat = path.stat()
    return {"path": str(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def reference_lengths(run: dict) -> dict[str, int]:
    reference = Path(run["reference"])
    require_file(reference)
    require_file(Path(f"{reference}.fai"))
    with pysam.FastaFile(str(reference)) as fasta:
        lengths = {chrom: fasta.get_reference_length(chrom) for chrom in run["chromosomes"]}
    if any(length != config.GRCH38_LENGTHS[chrom] for chrom, length in lengths.items()):
        raise ValueError(f"FASTA does not match canonical GRCh38 chromosome lengths: {reference}")
    return lengths


def check_bam(
    bam: Path, bai: Path, lengths: dict[str, int], *, allow_legacy_sort_header: bool = False
) -> dict:
    if bai.suffix not in {".bai", ".csi"}:
        raise ValueError(f"Expected a BAM index with .bai or .csi suffix: {bai}")
    require_file(bam)
    require_file(bai)
    pysam.quickcheck(str(bam))
    with pysam.AlignmentFile(
        str(bam), "rb", index_filename=str(bai), require_index=True
    ) as alignments:
        header = alignments.header.to_dict()
        sort_order = header.get("HD", {}).get("SO")
        legacy = allow_legacy_sort_header and sort_order in {None, "unknown", "unsorted"}
        if sort_order != "coordinate" and not legacy:
            raise ValueError(f"Expected a coordinate-sorted BAM, header SO={sort_order!r}: {bam}")
        for chrom, length in lengths.items():
            if alignments.get_reference_length(chrom) != length:
                raise ValueError(f"BAM and GRCh38 reference differ for {chrom}: {bam}")
        if legacy:
            checked = check_legacy_read_order(alignments, lengths)
            LOGGER.warning(
                "Trusted manifest BAM %s has header SO=%r. Verified indexed ordering on %d sampled records.",
                bam,
                sort_order,
                checked,
            )
        else:
            # Open the indexed iterator so an unreadable index fails before payload processing.
            next(alignments.fetch(next(iter(lengths)), 0, 1000), None)
            checked = None
    return {
        "bam": file_identity(bam),
        "index": file_identity(bai),
        "index_sha256": config.digest_file(bai),
        "header_sha256": config.digest_json(header),
        "header_sort_order": sort_order,
        "legacy_sampled_records": checked,
    }


def check_legacy_read_order(alignments: pysam.AlignmentFile, lengths: dict[str, int]) -> int:
    """Verify the prepared legacy BAMs by bounded indexed queries without modifying the inputs."""
    mapped = {item.contig: item.mapped for item in alignments.get_index_statistics()}
    if not any(mapped.get(chrom, 0) > 0 for chrom in lengths):
        raise ValueError("The BAM index reports no mapped reads in the requested scope")
    checked = 0
    for chrom, length in lengths.items():
        for quarter in (1, 2, 3):
            start = quarter * length // 4
            previous = -1
            for record in islice(alignments.fetch(chrom, start, min(start + 1000, length)), 32):
                if record.is_unmapped:
                    continue
                position = record.reference_start
                if record.reference_name != chrom or position < previous:
                    raise ValueError(f"Legacy BAM index returned unordered alignments on {chrom}")
                previous = position
                checked += 1
    if checked == 0:
        raise ValueError("Legacy BAM indexed probes did not find mapped alignments")
    return checked


def check_input_bam(run: dict, lengths: dict[str, int]) -> dict:
    return check_bam(
        Path(run["bam"]),
        Path(run["bai"]),
        lengths,
        allow_legacy_sort_header=run.get("legacy_sort_header", False),
    )


def alignment_config(run: dict) -> dict:
    lengths = reference_lengths(run)
    if run["mode"] == "existing_bam":
        check_input_bam(run, lengths)
        return run
    inputs = [Path(run["r1"]), Path(run["r2"]), Path(run["reference"])]
    inputs.extend(Path(f"{run['bwa_index']}.{suffix}") for suffix in BWA_SUFFIXES)
    fingerprint = config.digest_json(
        {
            "files": [file_identity(path) for path in inputs],
            "sample": run["sample_code"],
            "image": config.digest_file(config.IMAGES / config.ALIGNER_IMAGE),
            "wrapper": config.digest_file(config.SCRIPTS / "run_aligner.sh"),
        }
    )
    directory = config.RESULTS / "align" / fingerprint
    return {**run, "alignment_fingerprint": fingerprint, "alignment_directory": str(directory)}


def cnv_config(run: dict) -> dict:
    lengths = reference_lengths(run)
    bam = check_input_bam(run, lengths)
    image = config.IMAGES / config.CNV_IMAGE
    parameters = {
        "input_bam": run["bam"],
        "input_identity": bam,
        "chromosomes": run["chromosomes"],
        "reference": file_identity(Path(run["reference"])),
        "reference_lengths": lengths,
        "reference_fai_sha256": config.digest_file(Path(f"{run['reference']}.fai")),
        "image_sha256": config.digest_file(image),
        "wrapper_sha256": config.digest_file(config.SCRIPTS / "run_cnvpytor.sh"),
        "export_sha256": config.digest_file(Path(__file__).with_name("export.py")),
        "method": "read depth with GRCh38 GC correction and default CNVpytor filters",
    }
    metadata = {
        **{
            field: run[field]
            for field in (
                "project_code",
                "participant_code",
                "sample_code",
                "assembly",
                "scope",
                "bin_size",
            )
        },
        "caller_version": config.CALLER_VERSION,
        "schema_version": 1,
        "parameters": parameters,
    }
    fingerprint = config.digest_json(metadata)
    analysis_key = f"cnv-{run['sample_code']}-{fingerprint}"
    return {
        **run,
        "cnv_directory": str(config.RESULTS / "cnv" / fingerprint),
        "metadata": {**metadata, "analysis_key": analysis_key, "fingerprint": fingerprint},
    }


def read_manifest(directory: Path, fingerprint: str, names: tuple[str, ...]) -> dict:
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["fingerprint"] != fingerprint or set(manifest["files"]) != set(names):
        raise ValueError(f"Invalid output manifest: {directory}")
    for name in names:
        path = directory / name
        metadata = manifest["files"][name]
        if metadata != output_identity(path):
            raise ValueError(f"Output has changed since publication: {path}")
    return manifest


def output_identity(path: Path) -> dict:
    # The BAM can be tens of GB. The manifest checks its stat and the post-check reads header/index.
    if path.name == "aligned.bam":
        return {key: value for key, value in file_identity(path).items() if key != "path"}
    return {"size": path.stat().st_size, "sha256": config.digest_file(path)}


def reusable(
    directory: Path, fingerprint: str, files: tuple[str, ...], expected_cnv: dict | None = None
) -> bool:
    try:
        manifest = read_manifest(directory, fingerprint, files)
        if expected_cnv is not None:
            verify_cnv_manifest(directory, manifest["metadata"], expected_cnv)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        print(f"Recomputation required for {directory}: {error}")
        return False
    return True


def publish(
    stage: Path,
    final: Path,
    fingerprint: str,
    files: tuple[str, ...],
    metadata: dict,
    expected_cnv: dict | None = None,
) -> None:
    manifest = {
        "fingerprint": fingerprint,
        "files": {name: output_identity(stage / name) for name in files},
        "metadata": metadata,
        "published_at": datetime.now(UTC).isoformat(),
    }
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    final.parent.mkdir(parents=True, exist_ok=True)
    with (final.parent / f".{fingerprint}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if reusable(final, fingerprint, files, expected_cnv):
                return
            if final.exists():
                final.rename(final.with_name(f".{final.name}.invalid-{uuid4().hex}"))
            # Stage and final live under the same results mount. Readers see a complete directory.
            stage.rename(final)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def verify_alignment(run: dict, stage: Path | None) -> dict:
    lengths = reference_lengths(run)
    if run["mode"] == "existing_bam":
        check_input_bam(run, lengths)
        return run
    final = Path(run["alignment_directory"])
    fingerprint = run["alignment_fingerprint"]
    if stage is not None and stage.is_dir():
        check_bam(stage / BAM_FILES[0], stage / BAM_FILES[1], lengths)
        publish(stage, final, fingerprint, BAM_FILES, {"aligner_version": config.ALIGNER_VERSION})
    read_manifest(final, fingerprint, BAM_FILES)
    bam, bai = (final / name for name in BAM_FILES)
    check_bam(bam, bai, lengths)
    return {**run, "bam": str(bam), "bai": str(bai)}


def verify_cnv(run: dict, stage: Path | None, run_id: str) -> dict:
    final = Path(run["cnv_directory"])
    metadata = run["metadata"]
    fingerprint = metadata["fingerprint"]
    if stage is not None and stage.is_dir():
        count = normalize_exports(stage, run, reference_lengths(run))
        metadata = {
            **metadata,
            "record_count": count,
            "tsv_sha256": config.digest_file(stage / "calls.tsv"),
            "vcf_sha256": config.digest_file(stage / "calls.vcf"),
        }
        verify_cnv_manifest(stage, metadata, run["metadata"])
        publish(
            stage,
            final,
            fingerprint,
            CNV_FILES,
            {**metadata, "producer_run_id": run_id},
            expected_cnv=run["metadata"],
        )
    saved = read_manifest(final, fingerprint, CNV_FILES)
    verify_cnv_manifest(final, saved["metadata"], run["metadata"])
    return {"directory": str(final), "metadata": saved["metadata"]}


def verify_cnv_manifest(directory: Path, metadata: dict, expected: dict) -> None:
    if not isinstance(metadata, dict) or not all(metadata.get(k) == v for k, v in expected.items()):
        raise ValueError("CNV output metadata does not match the requested analysis")
    validate_published_cnv(directory, metadata)


def validate_published_cnv(directory: Path, metadata: dict) -> None:
    with (directory / "calls.tsv").open(newline="") as source:
        reader = csv.reader(source, delimiter="\t", strict=True)
        if tuple(next(reader, ())) != TSV_HEADER:
            raise ValueError("Unexpected normalized TSV header")
        tsv_calls = []
        lengths = metadata["parameters"]["reference_lengths"]
        for row in reader:
            if len(row) != len(TSV_HEADER):
                raise ValueError(f"Unexpected TSV field count at row {reader.line_num}")
            sample, assembly, chrom, start, end, kind, size, rd, bin_size, metrics = row
            first, last = int(start), int(end)
            ratio = float(rd)
            if (
                sample != metadata["sample_code"]
                or assembly != metadata["assembly"]
                or not 1 <= first <= last <= lengths.get(chrom, 0)
                or kind not in {"DEL", "DUP"}
                or int(size) != last - first + 1
                or not math.isfinite(ratio)
                or ratio < 0
                or int(bin_size) != metadata["bin_size"]
                or not isinstance(json.loads(metrics), dict)
            ):
                raise ValueError(f"Invalid normalized TSV at row {reader.line_num}")
            tsv_calls.append((chrom, first, last, kind))
    with pysam.VariantFile(str(directory / "calls.vcf")) as variants:
        if list(variants.header.samples) != [metadata["sample_code"]]:
            raise ValueError("Unexpected sample in normalized VCF")
        vcf_calls = [(r.contig, r.info["CNV_START"], r.stop, r.info["SVTYPE"]) for r in variants]
    for suffix in ("tsv", "vcf"):
        if config.digest_file(directory / f"calls.{suffix}") != metadata[f"{suffix}_sha256"]:
            raise ValueError(f"Unexpected normalized {suffix.upper()} checksum")
    if (
        tsv_calls != vcf_calls
        or len(set(tsv_calls)) != len(tsv_calls)
        or len(tsv_calls) != metadata["record_count"]
    ):
        raise ValueError("Normalized TSV and VCF calls disagree")
