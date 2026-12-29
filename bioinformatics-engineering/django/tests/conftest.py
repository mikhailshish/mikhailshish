import json
from dataclasses import replace

import pysam
import pytest

from registry import ingest, predictions, variants
from registry.traits import MARKERS


@pytest.fixture
def small_markers(monkeypatch):
    # Сохраняем реальные правила, но переносим маркеры в тестовый референс длиной 30 букв.
    markers = tuple(replace(marker, pos=12) for marker in MARKERS)
    for module in (ingest, predictions, variants):
        monkeypatch.setattr(module, "MARKERS", markers)
    monkeypatch.setattr(variants, "GRCH38_LENGTHS", {"chr2": 30, "chr16": 30})
    return markers


@pytest.fixture
def files(tmp_path, small_markers):
    reference = tmp_path / "test.fa"
    reference.write_text(
        ">chr1\n"
        + "A" * 30
        + "\n>chr2\n"
        + "A" * 11
        + "G"
        + "A" * 18
        + "\n>chr16\n"
        + "A" * 11
        + "C"
        + "A" * 18
        + "\n"
    )
    pysam.faidx(str(reference))

    def make(sample, name, records, lengths=(30, 30)):
        header = "\n".join(
            (
                "##fileformat=VCFv4.3",
                "##contig=<ID=chr1,length=30>",
                f"##contig=<ID=chr2,length={lengths[0]}>",
                f"##contig=<ID=chr16,length={lengths[1]}>",
                '##INFO=<ID=END,Number=1,Type=Integer,Description="End position">',
                '##FILTER=<ID=LowQual,Description="Low quality">',
                '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
                '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">',
                '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">',
                '##FORMAT=<ID=MIN_DP,Number=1,Type=Integer,Description="Minimum depth">',
                f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{sample}",
            )
        )
        path = tmp_path / name
        plain = path.with_suffix("")
        plain.write_text(
            header + "\n" + "".join("\t".join(map(str, record)) + "\n" for record in records)
        )
        # Формируем настоящие индексированные варианты для проверки путей чтения pysam.
        pysam.tabix_compress(str(plain), str(path), force=True)
        pysam.tabix_index(str(path), preset="vcf", force=True)
        return str(path)

    yield reference, make


@pytest.fixture
def manifest(tmp_path, files):
    reference, make = files
    # Фикстура включает целевой SNP, мультиаллельную запись, 0/0 и повтор координаты.
    variant = [
        ("chr1", 1, ".", "A", "G", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
        ("chr1", 2, ".", "A", "T,G", 50, "PASS", ".", "GT:GQ:DP", "0/2:50:30"),
        ("chr1", 3, ".", "A", "T", 50, "PASS", ".", "GT:GQ:DP", "0/0:50:30"),
        ("chr1", 4, ".", "A", "T", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
        ("chr1", 4, ".", "A", "G", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
        ("chr16", 11, ".", "A", "G", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
        ("chr16", 12, ".", "C", "T", 50, "PASS", ".", "GT:GQ:DP", "1|1:50:30"),
        ("chr16", 13, ".", "A", "G", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
    ]
    blocks = [
        ("chr2", 10, ".", "A", "<*>", ".", ".", "END=12", "GT:GQ:DP:MIN_DP", "0/0:50:.:29"),
    ]
    library_file = tmp_path / "library.bam"
    library_file.touch()
    jobs = []
    for sample in ("S1", "S2"):
        jobs.append(
            {
                "key": sample.lower(),
                "participant": sample,
                "sample": sample,
                "vcf": make(sample, sample + ".vcf.gz", variant),
                "gvcf": make(sample, sample + ".g.vcf.gz", blocks),
                "libraries": [
                    {"code": "L1", "files": [{"path": str(library_file), "role": "bam"}]}
                ],
                "qc": {"Mean coverage": "30×"},
            }
        )
    data = {
        "assembly": "GRCh38",
        "reference": str(reference),
        "project": {"name": "Учебный проект", "code": "demo"},
        "pipeline": {"name": "DeepVariant", "version": "1.10.0", "steps": ["Call"]},
        "jobs": jobs,
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    return path, data


@pytest.fixture
def imported(db, manifest):
    from django.core.management import call_command

    path, _ = manifest
    call_command("import_pipeline", "--manifest", str(path), "--limit", "3")
    call_command("predict_traits", "--all")
    return manifest
