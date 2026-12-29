from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from registry.ingest import import_job, load_manifest


class Command(BaseCommand):
    help = "Импортирует результаты одного пайплайна из JSON-манифеста."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--limit", type=int, default=200)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 0 <= limit <= 200:
            raise CommandError("--limit должен быть в диапазоне от 0 до 200")
        try:
            manifest = load_manifest(options["manifest"])
            # Команда разбирает аргументы и выводит счётчики. Импорт одного запуска выполняет import_job.
            for job in manifest["jobs"]:
                counts = import_job(manifest, job, limit, dry_run=options["dry_run"])
                suffix = " (dry-run)" if options["dry_run"] else ""
                counters = " ".join(
                    f"{key}={counts[key]}"
                    for key in sorted(set(counts) | {"created", "existing", "marker_unknown"})
                )
                self.stdout.write(f"{job['key']}{suffix} {counters}")
        except (KeyError, OSError, TypeError, ValidationError, ValueError) as error:
            raise CommandError(str(error)) from error
