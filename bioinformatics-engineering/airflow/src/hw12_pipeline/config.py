"""Resolve trusted manifest entries at task execution."""

import hashlib
import json
import os
import re
from pathlib import Path

CALLER_VERSION = "1.3.2"
ALIGNER_VERSION = "0.7.17"
CNV_IMAGE = f"cnvpytor-{CALLER_VERSION}.sif"
ALIGNER_IMAGE = f"aligner-bwa-{ALIGNER_VERSION}.sif"
DATA_ROOT = Path(os.environ.get("HW12_DATA_ROOT", "/opt/hw12/data")).resolve()
MANIFEST = Path(os.environ.get("HW12_MANIFEST", "/opt/airflow/manifests/samples.json"))
RESULTS = Path(os.environ.get("HW12_RESULTS", "/opt/hw12/results"))
IMAGES = Path(os.environ.get("HW12_IMAGES", "/opt/hw12/images"))
SCRIPTS = Path(os.environ.get("HW12_SCRIPTS", "/opt/hw12/scripts"))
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
SCOPE_CHROMS = {"wgs": [chrom for chrom in GRCH38_LENGTHS if chrom != "chrM"], "chr21": ["chr21"]}
SLUG = re.compile(r"[A-Za-z0-9_-]{1,50}")


def digest_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def digest_json(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def load_sample(sample_key: str, mode: str, scope: str, bin_size: int, manifest: Path) -> dict:
    if mode not in {"existing_bam", "fastq"} or scope not in SCOPE_CHROMS:
        raise ValueError(f"Unsupported mode or scope: {mode!r}, {scope!r}")
    if type(bin_size) is not int or not 100 <= bin_size <= 100_000 or bin_size % 100:
        raise ValueError("bin_size must be a multiple of 100 between 100 and 100000")
    document = json.loads(manifest.read_text())
    if sample_key not in document["samples"]:
        raise ValueError(f"Unknown sample {sample_key!r}")
    if document["assembly"] != "GRCh38":
        raise ValueError("HW12 only supports GRCh38")
    sample = document["samples"][sample_key]
    identity = {
        field: sample[field] for field in ("project_code", "participant_code", "sample_code")
    }
    if sample_key != identity["sample_code"] or not all(
        SLUG.fullmatch(code) for code in identity.values()
    ):
        raise ValueError(f"Invalid manifest identity for {sample_key!r}")
    expected_paths = ("bam", "bai") if mode == "existing_bam" else ("r1", "r2", "bwa_index")
    paths = {field: sample.get(field) for field in expected_paths}
    paths["reference"] = document["reference"]
    for field, value in paths.items():
        if not isinstance(value, str) or not value:
            raise ValueError(f"Manifest requires a {field} path for {sample_key}")
        path = (DATA_ROOT / value).resolve()
        if not path.is_relative_to(DATA_ROOT):
            raise ValueError(f"Manifest {field} path is outside HW12_DATA_ROOT: {sample_key}")
        paths[field] = str(path)
    return {
        **identity,
        **paths,
        "mode": mode,
        "assembly": "GRCh38",
        "bin_size": bin_size,
        "scope": scope,
        "chromosomes": SCOPE_CHROMS[scope],
        "legacy_sort_header": mode == "existing_bam" and sample.get("legacy_sort_header") is True,
    }


def runtime_options() -> list[str]:
    options = json.loads(os.environ.get("HW12_SINGULARITY_OPTIONS", "[]"))
    if not isinstance(options, list) or not all(isinstance(value, str) for value in options):
        raise ValueError("HW12_SINGULARITY_OPTIONS must be a JSON list of strings")
    return ["--cleanenv", *options]
