import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from threading import Barrier

import pytest
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.db import connection, connections
from django.test import Client
from django.urls import reverse

from registry import cnv
from registry.models import (
    CNVAnalysis,
    CNVCall,
    Job,
    Library,
    LibraryFile,
    Participant,
    Project,
    Sample,
)

TOKEN = token_urlsafe(24)
HEADERS = {"authorization": f"Bearer {TOKEN}"}
HEADER = (
    "sample_key\tassembly\tchrom\tstart\tend\tcnv_type\tsize_bp\trd_ratio"
    "\tbin_size\tcaller_metrics_json\n"
)
ROWS = (
    "SYNTH-01\tGRCh38\tchr10\t2001\t4000\tDEL\t2000\t0.45\t1000\t"
    '{"q0":0.01,"e_value_1":1.234567e-15,"e_value_3":null}\n',
    "SYNTH-01\tGRCh38\tchr2\t6001\t7000\tDUP\t1000\t1.5\t1000\t{}\n",
)


@pytest.fixture
def cnv_envelope(db, settings):
    settings.CNV_IMPORT_USER = "airflow_test"
    settings.CNV_IMPORT_TOKEN_SHA256 = hashlib.sha256(TOKEN.encode()).hexdigest()
    call_command("setup_cnv_import")
    call_command("setup_cnv_import")
    service = User.objects.get(username="airflow_test")
    assert service.has_perm("registry.add_cnvanalysis") and not service.has_usable_password()
    project = Project.objects.create(code="synthetic", name="Synthetic project")
    participant = Participant.objects.create(project=project, code="SYNTH-01")
    sample = Sample.objects.create(participant=participant, code="SYNTH-01")
    library = Library.objects.create(sample=sample, code="wgs-bam")
    LibraryFile.objects.create(library=library, role="bam", path="/example/synthetic.bam")
    return with_rows(
        {
            "project_code": "synthetic",
            "participant_code": "SYNTH-01",
            "sample_code": "SYNTH-01",
            "analysis_key": "synthetic-cnv-fixture",
            "assembly": "GRCh38",
            "scope": "Canonical chromosomes",
            "bin_size": 1000,
            "caller_version": "1.3.2",
            "schema_version": 1,
            "parameters": {"input_bam": "/example/synthetic.bam", "scale": 1e20},
            "vcf_sha256": "b" * 64,
            "fingerprint": "f" * 64,
        },
        ROWS,
    )


def with_rows(metadata, rows):
    tsv = HEADER + "".join(rows)
    return {
        "metadata": {
            **metadata,
            "record_count": len(rows),
            "tsv_sha256": hashlib.sha256(tsv.encode()).hexdigest(),
        },
        "tsv": tsv,
    }


def post(client, payload, headers=HEADERS):
    return client.post(
        reverse("cnv_upload"), payload, content_type="application/json", headers=headers
    )


def test_cnv_create_replay_status_and_conflict(client, cnv_envelope):
    first = post(client, cnv_envelope)
    assert first.status_code == 201
    created = first.json()
    assert created == {
        "analysis_id": CNVAnalysis.objects.get().pk,
        "analysis_key": "synthetic-cnv-fixture",
        "created": True,
        "record_count": 2,
        "tsv_sha256": cnv_envelope["metadata"]["tsv_sha256"],
        "url": reverse("cnv_detail", args=[CNVAnalysis.objects.get().pk]),
    }
    replay = post(client, cnv_envelope)
    assert replay.status_code == 200 and replay.json() == {**created, "created": False}
    status = client.get(reverse("cnv_status", args=[created["analysis_key"]]), headers=HEADERS)
    assert status.status_code == 200 and status.json() == replay.json()
    assert CNVCall.objects.count() == 2 and Job.objects.count() == 1
    assert Job.objects.get().libraries.get().code == "wgs-bam"
    assert set(Job.objects.get().files.values_list("role", flat=True)) == {"cnv-tsv", "cnv-vcf"}
    changed = with_rows(cnv_envelope["metadata"], ROWS[:1])
    assert post(client, changed).status_code == 409
    changed["metadata"]["analysis_key"] = "other"
    assert post(client, changed).status_code == 409
    assert CNVCall.objects.count() == 2 and Job.objects.count() == 1


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ("chrom", "chrom"),
        ("end", "coordinate"),
        ("ratio", "rd_ratio"),
        ("sample", "sample_key"),
        ("duplicate", "duplicate"),
        ("metrics", "caller_metrics_json"),
    ],
)
def test_cnv_invalid_row_rolls_back_all_rows(client, cnv_envelope, change, fragment):
    row = {
        "chrom": ROWS[1].replace("chr2", "chrUnknown"),
        "end": ROWS[1].replace("\t7000\t", "\t999999999\t"),
        "ratio": ROWS[1].replace("\t1.5\t", "\tinf\t"),
        "sample": ROWS[1].replace("SYNTH-01", "SYNTH-02"),
        "duplicate": ROWS[0],
        "metrics": ROWS[1].replace("{}", '{"q0":NaN}'),
    }[change]
    result = post(client, with_rows(cnv_envelope["metadata"], (ROWS[0], row)))
    assert result.status_code == 400
    assert result.json()["error"].startswith("Row 3:") and fragment in result.json()["error"]
    assert (
        not CNVAnalysis.objects.exists()
        and not CNVCall.objects.exists()
        and not Job.objects.exists()
    )


def test_cnv_api_bad_auth_size_metadata_and_sample(client, settings, cnv_envelope):
    reader = User.objects.create_user(username="reader")
    client.force_login(reader)
    assert post(client, cnv_envelope, headers={}).status_code == 401
    assert post(client, cnv_envelope, headers={"authorization": "Bearer wrong"}).status_code == 401
    service = User.objects.get(username=settings.CNV_IMPORT_USER)
    service.user_permissions.clear()
    assert post(client, cnv_envelope).status_code == 403
    call_command("setup_cnv_import")
    secure_client = Client(enforce_csrf_checks=True)
    for key, value in [("schema_version", True), ("tsv_sha256", "0" * 64), ("record_count", 3)]:
        changed = {**cnv_envelope, "metadata": {**cnv_envelope["metadata"], key: value}}
        assert post(secure_client, changed).status_code == 400
    missing = {**cnv_envelope, "metadata": {**cnv_envelope["metadata"], "project_code": "missing"}}
    assert post(secure_client, missing).status_code == 404
    assert not CNVAnalysis.objects.exists()
    assert post(secure_client, cnv_envelope).status_code == 201
    settings.CNV_IMPORT_MAX_BYTES = 100
    assert post(secure_client, cnv_envelope).status_code == 413


def test_cnv_pages_auth_natural_order_filters_and_zero_result(client, cnv_envelope):
    reader = User.objects.create_user(username="reader")
    url = reverse("cnv_list")
    assert client.get(url).status_code == 302
    client.force_login(reader)
    assert client.get(url).status_code == 403
    reader.user_permissions.add(Permission.objects.get(codename="view_sample"))
    assert "пока нет" in client.get(url).content.decode()
    created = post(client, cnv_envelope).json()
    job = Job.objects.get(key="synthetic-cnv-fixture")
    label = f"CNVpytor №{job.pk}"
    listing = client.get(url).content.decode()
    assert f'href="{created["url"]}">{label}</a>' in listing
    assert job.key not in listing
    detail = client.get(created["url"])
    assert detail.status_code == 200
    assert [call.chrom for call in detail.context["page"]] == ["chr2", "chr10"]
    html = detail.content.decode()
    assert f'href="{reverse("job_detail", args=[job.key])}">{label}</a>' in html
    assert html.count('popover role="dialog"') == 1
    assert "Качество" in html and "q0" in html and "E-value" in html
    assert 'title="1.234567e-15">1.2346e-15' in html
    assert "<dt>e_value_3</dt><dd>—</dd>" in html
    filtered = client.get(created["url"], {"chrom": "chr10", "type": "DEL"})
    assert [call.size_bp for call in filtered.context["page"]] == [2000]
    changed = with_rows(
        {**cnv_envelope["metadata"], "analysis_key": "zero", "fingerprint": "a" * 64}, ()
    )
    zero = post(client, changed)
    assert zero.status_code == 201 and zero.json()["record_count"] == 0
    assert "Обнаружено 0 CNV" in client.get(zero.json()["url"]).content.decode()


@pytest.mark.django_db(transaction=True)
def test_postgres_concurrent_replay(cnv_envelope, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Concurrent writer scenario requires PostgreSQL")
    barrier = Barrier(2, timeout=10)
    original_lookup = cnv.previous_import

    def synchronized_lookup(sample, metadata):
        result = original_lookup(sample, metadata)
        if result is None:
            barrier.wait()
        return result

    monkeypatch.setattr(cnv, "previous_import", synchronized_lookup)

    def import_concurrently():
        try:
            response = post(Client(), json.dumps(cnv_envelope))
            return response.status_code, response.json()["analysis_id"]
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(import_concurrently)
        second = pool.submit(import_concurrently)
        outcomes = [first.result(timeout=30), second.result(timeout=30)]
    assert sorted(status for status, _ in outcomes) == [200, 201]
    assert outcomes[0][1] == outcomes[1][1]
    assert CNVAnalysis.objects.count() == 1 and CNVCall.objects.count() == 2
