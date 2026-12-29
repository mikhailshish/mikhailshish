from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from registry.models import Job
from registry.predictions import predict_job


class Command(BaseCommand):
    help = "Рассчитывает оба признака для выбранного импортированного запуска."

    def add_arguments(self, parser):
        # Пользователь выбирает либо один запуск по ключу, либо все запуски.
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--job")
        group.add_argument("--all", action="store_true")

    def handle(self, *args, **options):
        jobs = Job.objects.filter(cnv_analysis__isnull=True).order_by("key")
        if options["job"]:
            jobs = jobs.filter(key=options["job"])
        if not jobs.exists():
            raise CommandError("Импортированные запуски не найдены")
        try:
            for job in jobs:
                # Чтение маркеров и запись прогнозов выполняются в predictions.py.
                results = predict_job(job.pk)
                self.stdout.write(
                    f"{job.key} " + " ".join(f"{key}={value}" for key, value in results.items())
                )
        except (KeyError, OSError, TypeError, ValidationError, ValueError) as error:
            raise CommandError(str(error)) from error
