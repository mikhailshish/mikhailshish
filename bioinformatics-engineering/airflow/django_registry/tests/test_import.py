import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import F

from registry.models import Genotype, Job, JobFile, Prediction
from registry.traits import MARKERS as REAL_MARKERS
from registry.traits import UNKNOWN, interpret


@pytest.mark.parametrize(
    ("marker", "bases", "expected"),
    [
        (REAL_MARKERS[0], ("C", "C"), "Влажный тип"),
        (REAL_MARKERS[0], ("T", "C"), "Влажный тип"),
        (REAL_MARKERS[0], ("T", "T"), "Сухой тип"),
        (REAL_MARKERS[1], ("G", "G"), "Маркер снижения активности"),
        (REAL_MARKERS[1], ("A", "G"), "Маркер сохранения активности"),
        (REAL_MARKERS[1], ("A", "A"), "Маркер сохранения активности"),
        (REAL_MARKERS[1], ("A",), UNKNOWN),
        (REAL_MARKERS[1], ("A", "N"), UNKNOWN),
    ],
)
def test_interpret(marker, bases, expected):
    assert interpret(marker, bases) == expected
    # Проверяем тот же генотип с обратным порядком аллелей.
    assert interpret(marker, bases[::-1]) == expected


@pytest.mark.django_db
def test_dry_run_and_repeated_import(manifest):
    path, _ = manifest
    out = StringIO()
    args = ("--manifest", str(path), "--limit", "3")
    # Сначала проверяем откат пробного запуска. Затем два реальных импорта проверяют повторы.
    call_command("import_pipeline", *args, "--dry-run", stdout=out)
    assert "dry-run" in out.getvalue()
    assert Job.objects.count() == Genotype.objects.count() == 0
    call_command("import_pipeline", *args, stdout=out)
    call_command("import_pipeline", *args, stdout=out)
    assert Job.objects.count() == 2
    assert JobFile.objects.count() == 12
    assert Genotype.objects.count() == 6
    assert "existing=3" in out.getvalue()
    calls = Genotype.objects.filter(job__key="s1").order_by(
        "coordinate__contig", "coordinate__position"
    )
    assert list(calls.values_list("coordinate__contig", "coordinate__position")) == [
        ("chr1", 1),
        ("chr16", 11),
        ("chr16", 12),
    ]
    assert not Genotype.objects.filter(
        allele1__base=F("coordinate__ref"), allele2__base=F("coordinate__ref")
    ).exists()


@pytest.mark.django_db
def test_predictions_preserve_sources_and_reference_without_gt(imported):
    assert Prediction.objects.count() == 4
    first = Prediction.objects.get(job__key="s1", trait__marker="rs17822931")
    assert first.outcome == "Сухой тип" and first.evidence["phased"]
    assert first.source.role == "vcf" and first.source.job_id == first.job_id
    second = Prediction.objects.get(job__key="s1", trait__marker="rs4988235")
    assert second.outcome == "Маркер снижения активности"
    assert second.evidence["pos"] < 12 == second.evidence["end"]
    assert second.evidence["depth_field"] == "MIN_DP"
    # Референсный блок остаётся доказательством даже при отсутствии строки Genotype.
    assert second.source.role == "gvcf"
    assert not Genotype.objects.filter(coordinate=second.coordinate).exists()
    call_command("predict_traits", "--job", "s1")
    assert Prediction.objects.count() == 4


@pytest.mark.django_db
def test_target_imported_even_without_general_selection(manifest):
    path, _ = manifest
    call_command("import_pipeline", "--manifest", str(path), "--limit", "0")
    assert Genotype.objects.count() == 2
    assert set(Genotype.objects.values_list("coordinate__position", flat=True)) == {12}


@pytest.mark.django_db
def test_conflicting_file_and_transaction_rollback(imported):
    path, data = imported
    original = JobFile.objects.get(job__key="s1", role="vcf").identity
    file = Path(data["jobs"][0]["vcf"])
    original_bytes = file.read_bytes()
    staged = file.with_name("replacement.vcf.gz")
    staged.write_bytes(original_bytes)
    # Содержимое совпадает, но замена файла меняет его идентичность.
    staged.replace(file)
    with pytest.raises(CommandError, match="Артефакты"):
        call_command("import_pipeline", "--manifest", str(path), "--limit", "3")
    with pytest.raises(CommandError, match="изменился"):
        call_command("predict_traits", "--job", "s1")
    assert JobFile.objects.get(job__key="s1", role="vcf").identity == original
    assert Prediction.objects.count() == 4


@pytest.mark.django_db
def test_missing_library_rolls_back(manifest):
    path, data = manifest
    data["jobs"][0]["libraries"][0]["files"][0]["path"] = "/missing/file"
    path.write_text(json.dumps(data))
    with pytest.raises(CommandError, match="абсолютный путь"):
        call_command("import_pipeline", "--manifest", str(path))
    assert Job.objects.count() == 0
    assert Genotype.objects.count() == 0


@pytest.mark.django_db
def test_rejects_duplicate_job_keys_and_invalid_limit(manifest):
    path, data = manifest
    with pytest.raises(CommandError, match="диапазоне"):
        call_command("import_pipeline", "--manifest", str(path), "--limit", "201")
    data["jobs"][1]["key"] = data["jobs"][0]["key"]
    path.write_text(json.dumps(data))
    with pytest.raises(CommandError, match="должны быть уникальны"):
        call_command("import_pipeline", "--manifest", str(path))
    assert Job.objects.count() == 0


@pytest.mark.django_db
def test_prediction_without_job_rejects_request():
    with pytest.raises(CommandError, match="не найдены"):
        call_command("predict_traits", "--job", "absent")
