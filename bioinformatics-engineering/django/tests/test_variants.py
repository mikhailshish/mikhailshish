import json

import pysam
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from registry.ingest import variant_inputs
from registry.models import Genotype, Job, Prediction
from registry.traits import UNKNOWN
from registry.variants import canonical_contig, mapped_contigs, marker_evidence


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("2", "chr2"),
        ("chr16", "chr16"),
        ("MT", "chrM"),
        ("GL001", "GL001"),
    ],
)
def test_contig_aliases_are_conservative(name, expected):
    assert canonical_contig(name) == expected
    with pytest.raises(ValueError, match="Неоднозначный"):
        mapped_contigs(["2", "chr2"])


@pytest.mark.parametrize(
    ("start", "end", "ref", "gt", "quality", "expected"),
    [
        (12, 14, "G", "0/0", "50", ""),
        (10, 12, "A", "0/0", "50", ""),
        (10, 13, "A", "0/0", "50", ""),
        (10, 11, "A", "0/0", "50", "нет записи"),
        (12, 14, "A", "0/0", "50", "REF начала"),
        (10, 14, "A", "./0", "50", "не подтверждает"),
        (10, 14, "A", "0/0", ".", "Недостаточные"),
        (10, 14, "A", "0/0", "19", "Недостаточные"),
    ],
)
def test_reference_block_boundaries(files, small_markers, start, end, ref, gt, quality, expected):
    fasta, make = files
    # Пустой VCF заставляет искать позицию 12 на границе или внутри блока gVCF.
    vcf = make("S1", "empty.vcf.gz", [])
    gvcf = make(
        "S1",
        "blocks.vcf.gz",
        [
            (
                "chr2",
                start,
                ".",
                ref,
                "<NON_REF>",
                ".",
                ".",
                f"END={end}",
                "GT:GQ:MIN_DP",
                f"{gt}:{quality}:12",
            ),
        ],
    )
    paths = {
        "vcf": vcf,
        "gvcf": gvcf,
        "reference": str(fasta),
        "fai": f"{fasta}.fai",
        "vcf_index": f"{vcf}.tbi",
        "gvcf_index": f"{gvcf}.tbi",
    }
    marker = small_markers[1]
    with variant_inputs(paths, "S1") as (variants, gvariants, reference, names):
        evidence = marker_evidence(variants, gvariants, reference, names, "S1", marker)
    if expected:
        assert expected in evidence.reason
        assert evidence.usable_call(marker) is None
    else:
        call = evidence.usable_call(marker)
        assert call is not None and call.bases == ("G", "G")


@pytest.mark.parametrize(
    ("records", "reason"),
    [
        ([("chr2", 11, ".", "AG", "A", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:12")], "перекрыт"),
        ([("chr2", 12, ".", "A", "G", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:12")], "REF или ALT"),
        ([("chr2", 12, ".", "G", "A", 50, "PASS", ".", "GT:GQ:DP", "./1:50:12")], "диплоидный GT"),
        ([("chr2", 12, ".", "G", "A", 50, "LowQual", ".", "GT:GQ:DP", "0/1:50:12")], "FILTER"),
        ([("chr2", 12, ".", "G", "A", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:12")] * 2, "Несколько"),
    ],
)
def test_invalid_exact_calls(files, small_markers, records, reason):
    fasta, make = files
    vcf = make("S1", "records.vcf.gz", records)
    gvcf = make("S1", "empty.g.vcf.gz", [])
    paths = {
        "vcf": vcf,
        "gvcf": gvcf,
        "reference": str(fasta),
        "fai": f"{fasta}.fai",
        "vcf_index": f"{vcf}.tbi",
        "gvcf_index": f"{gvcf}.tbi",
    }
    with variant_inputs(paths, "S1") as (variants, gvariants, reference, names):
        evidence = marker_evidence(variants, gvariants, reference, names, "S1", small_markers[1])
    assert reason in evidence.reason


@pytest.mark.django_db
def test_filtered_marker_does_not_consume_limit(manifest, files):
    path, data = manifest
    _, make = files
    data["jobs"] = data["jobs"][:1]
    data["jobs"][0]["vcf"] = make(
        "S1",
        "low-quality-target.vcf.gz",
        [
            ("chr2", 12, ".", "G", "A", 50, "PASS", ".", "GT:GQ:DP", "0/1:2:30"),
            ("chr2", 13, ".", "A", "T", 50, "PASS", ".", "GT:GQ:DP", "0/1:50:30"),
        ],
    )
    path.write_text(json.dumps(data))
    # Маркер с низким GQ пропускается, а единственное место остаётся обычному SNP.
    call_command("import_pipeline", "--manifest", str(path), "--limit", "1")
    assert list(Genotype.objects.values_list("coordinate__position", flat=True)) == [13]
    call_command("predict_traits", "--all")
    prediction = Prediction.objects.get(trait__marker="rs4988235")
    assert prediction.outcome == UNKNOWN and "Недостаточные" in prediction.reason


@pytest.mark.django_db
def test_wrong_assembly_in_header_and_empty_manifest(manifest, files):
    path, data = manifest
    _, make = files
    data["jobs"][0]["vcf"] = make("S1", "bad-length.vcf.gz", [], lengths=(29, 30))
    path.write_text(json.dumps(data))
    with pytest.raises(CommandError, match="не соответствует GRCh38"):
        call_command("import_pipeline", "--manifest", str(path))
    assert Job.objects.count() == 0
    data["jobs"].clear()
    path.write_text(json.dumps(data))
    with pytest.raises(CommandError, match="как минимум"):
        call_command("import_pipeline", "--manifest", str(path))


def test_target_ref_must_match_fasta(files, small_markers):
    fasta, make = files
    fasta.write_text(fasta.read_text().replace("G", "A"))
    pysam.faidx(str(fasta))
    vcf = make("S1", "empty.vcf.gz", [])
    gvcf = make("S1", "empty.g.vcf.gz", [])
    paths = {
        "vcf": vcf,
        "gvcf": gvcf,
        "reference": str(fasta),
        "fai": f"{fasta}.fai",
        "vcf_index": f"{vcf}.tbi",
        "gvcf_index": f"{gvcf}.tbi",
    }
    with variant_inputs(paths, "S1") as (variants, gvariants, reference, names):
        evidence = marker_evidence(variants, gvariants, reference, names, "S1", small_markers[1])
    assert evidence.role == "reference" and "FASTA" in evidence.reason


@pytest.mark.django_db
def test_rejects_mismatched_header_sample(manifest, files):
    path, data = manifest
    _, make = files
    data["jobs"][0]["vcf"] = make("OTHER", "other.vcf.gz", [])
    path.write_text(json.dumps(data))
    with pytest.raises(CommandError, match="в заголовке ожидается только образец S1"):
        call_command("import_pipeline", "--manifest", str(path))
    assert Job.objects.count() == 0
