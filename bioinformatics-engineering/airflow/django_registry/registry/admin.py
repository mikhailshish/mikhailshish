from django.contrib import admin

from .models import Participant, Pipeline, Project, Sample


# Коды и связи участвуют в повторном импорте. Админка фиксирует их после создания записи.
class StableCodeAdmin(admin.ModelAdmin):
    fields_restricted_after_creation: tuple[str, ...] = ()

    def get_readonly_fields(self, request, obj=None):
        return tuple(self.fields_restricted_after_creation) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Project)
class ProjectAdmin(StableCodeAdmin):
    fields_restricted_after_creation = ("code",)
    list_display = ("code", "name")


@admin.register(Participant)
class ParticipantAdmin(StableCodeAdmin):
    fields_restricted_after_creation = ("code", "project")
    list_display = ("code", "project")


@admin.register(Pipeline)
class PipelineAdmin(StableCodeAdmin):
    fields_restricted_after_creation = ("name", "version")
    list_display = ("name", "version")


@admin.register(Sample)
class SampleAdmin(StableCodeAdmin):
    fields_restricted_after_creation = ("code", "participant")
    list_display = ("code", "participant")
