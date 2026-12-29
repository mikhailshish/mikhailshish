import pytest
from django.core.exceptions import ValidationError
from django.db import transaction

from registry.models import Allele, Coordinate, Genotype, Job, JobLibrary, Prediction


def test_job_cannot_associate_library_of_other_sample(imported):
    first, second = Job.objects.order_by("key")
    library = second.libraries.get()
    with pytest.raises(ValidationError, match="принадлежать"):
        JobLibrary.objects.create(job=first, library=library)
    # Проверяем и прямое создание связи, и добавление с каждой стороны отношения.
    with pytest.raises(ValidationError, match="принадлежать"), transaction.atomic():
        first.libraries.add(library)
    with pytest.raises(ValidationError, match="принадлежать"), transaction.atomic():
        library.job_set.add(first)
    assert list(first.libraries.all()) != list(second.libraries.all())


def test_genotype_rejects_cross_sample_cross_locus_and_ref(imported):
    job, other = Job.objects.order_by("key")
    example = job.genotypes.select_related("allele1", "allele2").get(coordinate__position=1)
    locus = Coordinate.objects.create(assembly="GRCh38", contig="chr8", position=1, ref="A")
    reference = Allele.objects.create(coordinate=locus, base="A")
    value = Genotype(
        job=job,
        sample=other.sample,
        coordinate=locus,
        allele1=example.allele1,
        allele2=example.allele2,
    )
    with pytest.raises(ValidationError, match="образцом запуска"):
        value.save()
    # Исправляем поля по одному, чтобы проверить каждое ограничение модели отдельно.
    value.sample = job.sample
    with pytest.raises(ValidationError, match="координате"):
        value.save()
    value.allele1 = value.allele2 = reference
    with pytest.raises(ValidationError, match="Референсный"):
        value.save()


def test_prediction_rejects_foreign_source(imported):
    a = Prediction.objects.get(job__key="s1", trait__marker="rs17822931")
    b = Prediction.objects.get(job__key="s2", trait__marker="rs17822931")
    a.source = b.source
    with pytest.raises(ValidationError, match="этому запуску"):
        a.save()
    a.refresh_from_db()
    assert a.source.job_id == a.job_id


def test_model_string_labels(imported):
    job = Job.objects.get(key="s1")
    sample = job.sample
    prediction = job.predictions.get(trait__marker="rs17822931")
    assert str(job) == "s1"
    assert str(sample) == "S1"
    assert str(sample.participant) == "S1"
    assert str(sample.participant.project) == "Учебный проект"
    assert str(job.pipeline) == "DeepVariant 1.10.0"
    assert str(job.libraries.get()) == "L1"
    assert str(prediction.trait) == "Тип ушной серы"
