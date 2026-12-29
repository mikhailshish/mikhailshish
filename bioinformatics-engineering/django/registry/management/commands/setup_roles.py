from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Создаёт группы доступа к реестру. Назначение пользователей выполняется в admin."

    @transaction.atomic
    def handle(self, *args, **options):
        for name, codes in (
            ("Читатели реестра", ["view_sample"]),
            ("Редакторы реестра", ["view_sample", "change_sample"]),
        ):
            group, _ = Group.objects.get_or_create(name=name)
            # Повтор команды приводит набор разрешений к заданному списку для каждой роли.
            group.permissions.set(
                Permission.objects.filter(
                    content_type__app_label="registry",
                    content_type__model="sample",
                    codename__in=codes,
                )
            )
            self.stdout.write(name)
