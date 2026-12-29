from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Регистрирует настроенного сервисного пользователя для импорта CNV."

    @transaction.atomic
    def handle(self, *args, **options):
        username = settings.CNV_IMPORT_USER
        if not username:
            raise CommandError("Set REGISTRY_CNV_IMPORT_USER")
        user, created = User.objects.get_or_create(username=username)
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        if user.is_staff or user.is_superuser or user.has_usable_password():
            raise CommandError("Choose a dedicated username without an interactive login")
        permission = Permission.objects.get(
            content_type__app_label="registry", codename="add_cnvanalysis"
        )
        user.user_permissions.add(permission)
        self.stdout.write(f"CNV import permission granted to {user.username}")
