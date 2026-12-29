from django.db import transaction

from .ingest import coordinate_for, file_identity, variant_inputs
from .models import Job, Phenotype, Prediction, Trait
from .traits import MARKERS, RULE_VERSION, UNKNOWN, interpret
from .variants import marker_evidence


@transaction.atomic
def predict_job(job_id: int) -> dict[str, int]:
    # Блокировка строки запуска в PostgreSQL сериализует параллельные расчёты для него.
    job = Job.objects.select_for_update().select_related("sample").get(pk=job_id)
    files = {file.role: file for file in job.files.all()}
    paths = {}
    for role, file in files.items():
        if file_identity(file.path) != file.identity:
            raise ValueError(f"Артефакт {job.key}/{role} изменился")
        paths[role] = file.path
    results = {"created": 0, "existing": 0, "unknown": 0}
    with variant_inputs(paths, job.sample.code) as (vcf, gvcf, reference, names):
        category, _ = Phenotype.objects.get_or_create(
            code="single-marker", defaults={"name": "Одноточечные прогнозы"}
        )
        # Повторно читаем целевые позиции из исходных файлов, включая референсные блоки gVCF.
        for marker in MARKERS:
            evidence = marker_evidence(vcf, gvcf, reference, names, job.sample.code, marker)
            call = evidence.usable_call(marker)
            outcome = interpret(marker, call.bases) if call else UNKNOWN
            trait, _ = Trait.objects.get_or_create(
                marker=marker.rsid, defaults={"phenotype": category, "name": marker.name}
            )
            coordinate = coordinate_for(marker.contig, marker.pos, marker.ref)
            # Повтор расчёта той же версией правила обновляет существующий прогноз.
            _, created = Prediction.objects.update_or_create(
                job=job,
                trait=trait,
                rule_version=RULE_VERSION,
                defaults={
                    "coordinate": coordinate,
                    "source": files.get(evidence.role or ""),
                    "outcome": outcome,
                    "reason": evidence.reason,
                    "evidence": evidence.data,
                },
            )
            results["created" if created else "existing"] += 1
            if outcome == UNKNOWN:
                results["unknown"] += 1
    if any(file_identity(file.path) != file.identity for file in files.values()):
        raise ValueError(f"Артефакты {job.key} изменились во время расчёта")
    return results
