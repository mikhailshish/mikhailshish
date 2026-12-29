import csv
import json
from pathlib import Path

import pysam
import pytest
from airflow.providers.http.operators.http import HttpOperator
from airflow.providers.singularity.operators.singularity import SingularityOperator
from airflow.sdk.exceptions import AirflowFailException
from airflow.serialization.serialized_objects import DagSerialization
from requests import Response

from dags.cnv_pipeline import pipeline
from hw12_pipeline import artifacts, config
from hw12_pipeline.export import normalize_exports
from hw12_pipeline.operators import check_import_response


def test_dag_graph_and_serialization():
    dag = pipeline
    assert dag is not None
    assert isinstance(dag.get_task("run_aligner"), SingularityOperator)
    assert isinstance(dag.get_task("run_cnvpytor"), SingularityOperator)
    assert isinstance(dag.get_task("upload_cnv"), HttpOperator)
    for join, branches in [
        ("verify_bam", {"reuse_bam", "run_aligner"}),
        ("verify_cnv_outputs", {"reuse_cnv", "run_cnvpytor"}),
    ]:
        operator = dag.get_task(join)
        assert operator.upstream_task_ids >= branches
        assert operator.trigger_rule == "none_failed_min_one_success"
    assert "upload_cnv" in dag.get_task("verify_import").upstream_task_ids
    assert DagSerialization.to_dict(dag)


def test_manifest_allowlist_and_absent_fastq_entries(tmp_path, monkeypatch):
    manifest = Path(__file__).parents[1] / "manifests" / "samples.json"
    data_root = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_ROOT", data_root)
    run = config.load_sample("HG002", "existing_bam", "chr21", 1000, manifest)
    assert run["bam"] == str(data_root / "bam/HG002.GRCh38.60x.1.bam")
    assert run["chromosomes"] == ["chr21"]
    with pytest.raises(ValueError, match="requires a r1 path"):
        config.load_sample("HG002", "fastq", "chr21", 1000, manifest)
    with pytest.raises(ValueError, match="Unknown sample"):
        config.load_sample("../outside", "existing_bam", "chr21", 1000, manifest)
    document = json.loads(manifest.read_text())
    document["samples"]["HG002"]["bam"] = "../outside.bam"
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="bam path is outside HW12_DATA_ROOT"):
        config.load_sample("HG002", "existing_bam", "chr21", 1000, invalid)


@pytest.fixture
def reference(tmp_path):
    path = tmp_path / "reference.fa"
    path.write_text(">chr21\n" + "A" * 100 + "\n")
    pysam.faidx(str(path))
    return path


def test_alignment_checks_fail_missing_files_and_wrong_assembly(tmp_path, reference, monkeypatch):
    run = {
        "mode": "existing_bam",
        "bam": str(tmp_path / "absent.bam"),
        "bai": str(tmp_path / "absent.bam.bai"),
        "reference": str(reference),
        "chromosomes": ["chr21"],
    }
    with pytest.raises(ValueError, match="GRCh38 chromosome lengths"):
        artifacts.alignment_config(run)
    monkeypatch.setitem(config.GRCH38_LENGTHS, "chr21", 100)
    with pytest.raises(ValueError, match="Missing or empty file.*absent.bam"):
        artifacts.alignment_config(run)
    with pytest.raises(ValueError, match="Missing or empty file.*r1.fq"):
        artifacts.alignment_config(
            {
                **run,
                "mode": "fastq",
                "r1": str(tmp_path / "r1.fq"),
                "r2": str(tmp_path / "r2.fq"),
                "bwa_index": str(reference),
            }
        )


def test_bam_index_from_manifest_remains_usable_with_container_names(tmp_path, monkeypatch):
    bam = tmp_path / "source.bam"
    bai = tmp_path / "manifest-index.bai"
    header = {"HD": {"SO": "coordinate"}, "SQ": [{"SN": "chr21", "LN": 100}]}
    with pysam.AlignmentFile(str(bam), "wb", header=header):
        pass
    pysam.index("-o", str(bai), str(bam))
    assert artifacts.check_bam(bam, bai, {"chr21": 100})["index"]["path"] == str(bai)
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "input.bam").symlink_to(bam)
    (stage / "input.bam.bai").symlink_to(bai)
    monkeypatch.chdir(stage)
    with pysam.AlignmentFile("input.bam", "rb", require_index=True) as input_bam:
        assert input_bam.has_index()


def test_legacy_manifest_can_verify_index_despite_unsorted_label(tmp_path):
    bam = tmp_path / "legacy.bam"
    bai = tmp_path / "legacy.bam.bai"
    header = {"HD": {"SO": "unsorted"}, "SQ": [{"SN": "chr21", "LN": 100}]}
    with pysam.AlignmentFile(str(bam), "wb", header=header) as output:
        for start in (27, 51, 79):
            read = pysam.AlignedSegment(output.header)
            read.query_name = f"fixture-{start}"
            read.query_sequence = "A" * 10
            read.reference_id = 0
            read.reference_start = start
            read.cigartuples = [(0, 10)]
            output.write(read)
    pysam.index(str(bam))
    with pytest.raises(ValueError, match="header SO='unsorted'"):
        artifacts.check_bam(bam, bai, {"chr21": 100})
    checked = artifacts.check_bam(bam, bai, {"chr21": 100}, allow_legacy_sort_header=True)
    assert checked["header_sort_order"] == "unsorted" and checked["legacy_sampled_records"] > 0


def write_native(directory, *, calls=True):
    row = "HG002\trd_mean_shift\tdeletion\tchr21\t1.0\t200.0\t200.0\t0.5\t1e-8\t0.1\tnan\t0.3\t0.0\t0.1\t0\n"
    (directory / "raw.tsv").write_text(row if calls else "")
    header = pysam.VariantHeader()
    header.contigs.add("chr21", length=100)
    header.add_line('##INFO=<ID=END,Number=1,Type=Integer,Description="End">')
    header.add_line('##INFO=<ID=SVTYPE,Number=1,Type=String,Description="Type">')
    if calls:
        header.add_sample("HG002")
    with pysam.VariantFile(str(directory / "raw.vcf"), "w", header=header) as vcf:
        if calls:
            record = vcf.new_record(
                contig="chr21", start=1, stop=200, alleles=("N", "<DEL>"), info={"SVTYPE": "DEL"}
            )
            vcf.write(record)


def configure_sample(reference):
    return {
        "sample_code": "HG002",
        "assembly": "GRCh38",
        "bin_size": 100,
        "chromosomes": ["chr21"],
        "reference": str(reference),
    }


def test_export_checks_both_formats_and_normalizes_chromosome_boundaries(tmp_path, reference):
    write_native(tmp_path)
    run = configure_sample(reference)
    assert normalize_exports(tmp_path, run, {"chr21": 100}) == 1
    with (tmp_path / "calls.tsv").open() as source:
        row = next(csv.DictReader(source, delimiter="\t"))
    assert [row[name] for name in ("start", "end", "size_bp", "rd_ratio")] == [
        "1",
        "100",
        "100",
        "0.5",
    ]
    metrics = json.loads(row["caller_metrics_json"])
    assert metrics["caller_end"] == 200 and metrics["e_value_3"] is None
    with pysam.VariantFile(str(tmp_path / "calls.vcf")) as vcf:
        call = next(vcf)
        assert call.ref == "A" and call.stop == 100 and call.info["CNV_START"] == 1
        assert call.samples["HG002"]["GT"] == (None, None)
    original = tmp_path / "raw.tsv"
    raw_tsv = original.read_text()
    original.write_text(raw_tsv.replace("deletion", "duplication"))
    with pytest.raises(ValueError, match="TSV and VCF calls disagree"):
        normalize_exports(tmp_path, run, {"chr21": 100})
    original.write_text(raw_tsv.replace("\t1.0\t", "\t1.5\t"))
    with pytest.raises(ValueError, match="invalid CNVpytor integer"):
        normalize_exports(tmp_path, run, {"chr21": 100})


def test_publish_empty_cnv_and_reject_mixed_or_partial_reuse(tmp_path, reference, monkeypatch):
    monkeypatch.setitem(config.GRCH38_LENGTHS, "chr21", 100)
    final = tmp_path / "published"
    stage = tmp_path / "attempt"
    stage.mkdir()
    write_native(stage, calls=False)
    expected = {
        "sample_code": "HG002",
        "assembly": "GRCh38",
        "bin_size": 100,
        "parameters": {"reference_lengths": {"chr21": 100}},
        "fingerprint": "identity",
    }
    run = {**configure_sample(reference), "cnv_directory": str(final), "metadata": expected}
    output = artifacts.verify_cnv(run, stage, "run1")
    assert output["metadata"]["record_count"] == 0
    assert not stage.exists() and artifacts.reusable(
        final, "identity", artifacts.CNV_FILES, expected
    )
    assert artifacts.verify_cnv(run, None, "run2") == output
    assert artifacts.verify_cnv(run, stage, "run1-retried") == output
    assert not artifacts.reusable(
        final, "identity", artifacts.CNV_FILES, {**expected, "bin_size": 200}
    )
    tsv = final / "calls.tsv"
    tsv.write_text(tsv.read_text() + "HG003\tGRCh38\tchr21\t1\t100\tDEL\t100\t0.5\t100\t{}\n")
    manifest_path = final / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"]["calls.tsv"] = artifacts.output_identity(tsv)
    manifest["metadata"]["tsv_sha256"] = config.digest_file(tsv)
    manifest_path.write_text(json.dumps(manifest))
    assert not artifacts.reusable(final, "identity", artifacts.CNV_FILES, expected)
    (final / "calls.vcf").unlink()
    assert not artifacts.reusable(final, "identity", artifacts.CNV_FILES, expected)


def test_http_response_verifies_identity_and_exact_types():
    response = Response()
    response.status_code = 201
    expected = {"record_count": 1, "analysis_key": "analysis", "tsv_sha256": "digest"}
    payload = {**expected, "analysis_id": 7, "created": True, "url": "/cnv/7/"}
    response._content = json.dumps(payload).encode()
    assert check_import_response(response, expected) == payload
    for change in [{"record_count": True}, {"created": False}, {"url": "https://bad.test/"}]:
        response._content = json.dumps({**payload, **change}).encode()
        with pytest.raises(AirflowFailException):
            check_import_response(response, expected)
