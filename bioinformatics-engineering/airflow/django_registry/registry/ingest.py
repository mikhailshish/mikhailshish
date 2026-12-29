import json
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

import pysam
from django.db import transaction

from .models import (
    Allele,
    Coordinate,
    Genotype,
    Job,
    JobFile,
    JobLibrary,
    Library,
    LibraryFile,
    Participant,
    Pipeline,
    PipelineStep,
    Project,
    Sample,
)
from .traits import MARKERS
from .variants import Call, marker_evidence, selected_calls, verify_inputs

ASSEMBLY = "GRCh38"


def load_manifest(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("assembly") != ASSEMBLY:
        raise ValueError(f"Манифест должен указывать assembly={ASSEMBLY}")
    jobs = manifest["jobs"]
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("Манифест должен содержать как минимум один запуск")
    if len({job["key"] for job in jobs}) != len(jobs):
        raise ValueError("Ключи запусков в манифесте должны быть уникальны")
    return manifest


def file_identity(path: str) -> str:
    location = Path(path)
    if not location.is_absolute() or not location.is_file():
        raise ValueError(f"Ожидается абсолютный путь к файлу: {path}")
    metadata = location.stat()
    # Меняется при замене файла и при правке на месте, даже с восстановленным mtime.
    return f"{metadata.st_dev}:{metadata.st_ino}:{metadata.st_size}:{metadata.st_mtime_ns}:{metadata.st_ctime_ns}"


def artifacts(manifest: dict, job: dict) -> dict[str, str]:
    paths = {"reference": manifest["reference"], "vcf": job["vcf"], "gvcf": job["gvcf"]}
    paths["fai"] = f"{paths['reference']}.fai"
    compressed_fasta_index = f"{paths['reference']}.gzi"
    if Path(compressed_fasta_index).is_file():
        paths["gzi"] = compressed_fasta_index
    # Если рядом лежат оба типа индекса, выбор должен быть явным в манифесте.
    for role in ("vcf", "gvcf"):
        key = f"{role}_index"
        if key in job:
            paths[key] = job[key]
            continue
        indexes = [
            f"{paths[role]}{suffix}"
            for suffix in (".tbi", ".csi")
            if Path(f"{paths[role]}{suffix}").is_file()
        ]
        if len(indexes) != 1:
            raise ValueError(f"Укажите один {key} в манифесте для {job['key']}")
        paths[key] = indexes[0]
    return paths


@contextmanager
def variant_inputs(paths: dict[str, str], sample: str):
    # При ошибке проверки автоматически закрываются все уже открытые файлы.
    with ExitStack() as stack:
        vcf = stack.enter_context(
            pysam.VariantFile(paths["vcf"], index_filename=paths["vcf_index"])
        )
        gvcf = stack.enter_context(
            pysam.VariantFile(paths["gvcf"], index_filename=paths["gvcf_index"])
        )
        reference = stack.enter_context(
            pysam.FastaFile(paths["reference"], filepath_index=paths["fai"])
        )
        names = verify_inputs(vcf, gvcf, reference, sample)
        yield vcf, gvcf, reference, names


def save_job(manifest: dict, item: dict, limit: int) -> Job:
    project_data = manifest["project"]
    project, _ = Project.objects.get_or_create(
        code=project_data["code"], defaults={"name": project_data["name"]}
    )
    participant, _ = Participant.objects.get_or_create(project=project, code=item["participant"])
    sample, _ = Sample.objects.get_or_create(participant=participant, code=item["sample"])
    pipeline_data = manifest["pipeline"]
    pipeline, _ = Pipeline.objects.get_or_create(
        name=pipeline_data["name"], version=pipeline_data["version"]
    )
    for order, name in enumerate(pipeline_data.get("steps", []), 1):
        step, _ = PipelineStep.objects.get_or_create(
            pipeline=pipeline, order=order, defaults={"name": name}
        )
        if step.name != name:
            raise ValueError(f"Порядок шагов отличается для версии {pipeline.version}")
    # Ключ идентифицирует запуск с конкретным образцом, пайплайном и лимитом выборки.
    job, _ = Job.objects.select_for_update().get_or_create(
        key=item["key"],
        defaults={
            "sample": sample,
            "pipeline": pipeline,
            "notes": item.get("notes", ""),
            "qc": item.get("qc", {}),
            "genotype_limit": limit,
        },
    )
    if (job.sample_id, job.pipeline_id, job.genotype_limit) != (sample.pk, pipeline.pk, limit):
        raise ValueError(f"Запуск {job.key} изменился. Укажите новую версию ключа.")
    requested_libraries = item.get("libraries", [])
    old_libraries = set(job.libraries.values_list("code", flat=True))
    if old_libraries and old_libraries != {entry["code"] for entry in requested_libraries}:
        raise ValueError(f"Библиотеки запуска {job.key} изменились")
    for entry in requested_libraries:
        library, _ = Library.objects.get_or_create(sample=sample, code=entry["code"])
        JobLibrary.objects.get_or_create(job=job, library=library)
        for file in entry.get("files", []):
            file_identity(file["path"])
            LibraryFile.objects.get_or_create(library=library, role=file["role"], path=file["path"])
    return job


def coordinate_for(contig: str, pos: int, ref: str) -> Coordinate:
    coordinate, _ = Coordinate.objects.get_or_create(
        assembly=ASSEMBLY, contig=contig, position=pos, defaults={"ref": ref}
    )
    # REF должен совпадать у всех вызовов для одной координаты данной сборки.
    if coordinate.ref != ref:
        raise ValueError(f"Конфликт REF на {contig}:{pos}")
    return coordinate


def save_call(job: Job, call: Call) -> bool:
    coordinate = coordinate_for(call.contig, call.pos, call.ref)
    bases = [
        Allele.objects.get_or_create(coordinate=coordinate, base=base)[0] for base in call.bases
    ]
    genotype, created = Genotype.objects.get_or_create(
        job=job,
        coordinate=coordinate,
        defaults={
            "sample": job.sample,
            "allele1": bases[0],
            "allele2": bases[1],
            "phased": call.phased,
        },
    )
    if (genotype.allele1_id, genotype.allele2_id, genotype.phased) != (
        bases[0].pk,
        bases[1].pk,
        call.phased,
    ):
        raise ValueError(f"Конфликт GT на {call.contig}:{call.pos}")
    return created


def check_artifacts(job: Job, paths: dict, identities: dict) -> None:
    saved = {
        artifact.role: (artifact.path, artifact.identity)
        for artifact in JobFile.objects.filter(job=job)
    }
    observed = {role: (path, identities[role]) for role, path in paths.items()}
    # Источник уже импортированного запуска фиксируется при первой записи.
    if saved and saved != observed:
        raise ValueError(f"Артефакты запуска {job.key} изменились. Укажите новый ключ.")
    if not saved:
        JobFile.objects.bulk_create(
            [
                JobFile(job=job, role=role, path=path, identity=identity)
                for role, (path, identity) in observed.items()
            ]
        )


def import_job(manifest: dict, item: dict, limit: int, *, dry_run: bool) -> Counter:
    paths = artifacts(manifest, item)
    identities = {role: file_identity(path) for role, path in paths.items()}
    counts: Counter = Counter()
    sample = item["sample"]
    with variant_inputs(paths, sample) as (vcf, gvcf, reference, names):
        excluded = set()
        targets = []
        # Проверяем целевые локусы независимо от ограничения общей выборки.
        for marker in MARKERS:
            evidence = marker_evidence(vcf, gvcf, reference, names, sample, marker)
            if evidence.reason:
                counts["marker_unknown"] += 1
                excluded.add((marker.contig, marker.pos))
                continue
            call = evidence.usable_call(marker)
            if call and call.bases != (marker.ref, marker.ref):
                targets.append(call)
        # После индексных запросов возвращаемся к началу VCF для последовательного отбора.
        vcf.reset()
        calls = selected_calls(vcf, sample, limit, counts, excluded)
        calls.extend(call for call in targets if call not in calls)
    if identities != {role: file_identity(path) for role, path in paths.items()}:
        raise ValueError("Файлы изменились во время чтения")
    # Транзакция охватывает один запуск вместе с его файлами и генотипами.
    with transaction.atomic():
        job = save_job(manifest, item, limit)
        check_artifacts(job, paths, identities)
        for call in calls:
            counts["created" if save_call(job, call) else "existing"] += 1
        # Пробный импорт проходит реальные проверки записи, а затем откатывает изменения.
        if dry_run:
            transaction.set_rollback(True)
    return counts
