from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import m2m_changed
from django.dispatch import receiver


class RegistryModel(models.Model):
    objects = models.Manager()

    class Meta:
        abstract = True


class Project(RegistryModel):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=180)

    def __str__(self):
        return self.name


class Participant(RegistryModel):
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    code = models.SlugField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="participant_code")]

    def __str__(self):
        return self.code


class Sample(RegistryModel):
    participant = models.ForeignKey(Participant, on_delete=models.PROTECT)
    code = models.SlugField()
    description = models.TextField(blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["participant", "code"], name="sample_code")]

    def __str__(self):
        return self.code


class Library(RegistryModel):
    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="libraries")
    code = models.CharField(max_length=120)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sample", "code"], name="library_code")]

    def __str__(self):
        return self.code


class LibraryFile(RegistryModel):
    library = models.ForeignKey(Library, on_delete=models.PROTECT, related_name="files")
    role = models.CharField(max_length=32)
    path = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["library", "role", "path"], name="library_artifact")
        ]


class Pipeline(RegistryModel):
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "version"], name="pipeline_version")]

    def __str__(self):
        return f"{self.name} {self.version}"


class PipelineStep(RegistryModel):
    pipeline = models.ForeignKey(Pipeline, on_delete=models.PROTECT, related_name="steps")
    order = models.PositiveIntegerField()
    name = models.CharField(max_length=160)

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["pipeline", "order"], name="pipeline_step_order")
        ]


# Запуск привязывает конкретный образец к версии пайплайна и его артефактам.
class Job(RegistryModel):
    key = models.SlugField(max_length=120, unique=True)
    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="jobs")
    pipeline = models.ForeignKey(Pipeline, on_delete=models.PROTECT)
    libraries = models.ManyToManyField(Library, through="JobLibrary")
    status = models.CharField(max_length=32, default="imported")
    notes = models.TextField(blank=True, default="")
    qc = models.JSONField(default=dict, blank=True)
    genotype_limit = models.PositiveIntegerField(default=200)

    @property
    def short_label(self):
        return f"{self.pipeline.name} №{self.pk}"

    def __str__(self):
        return self.key


class JobLibrary(RegistryModel):
    job = models.ForeignKey(Job, on_delete=models.PROTECT)
    library = models.ForeignKey(Library, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "library"], name="job_library")]

    def clean(self):
        if self.job_id and self.library_id and self.job.sample_id != self.library.sample_id:  # ty: ignore[missing-attribute]
            raise ValidationError({"library": "Библиотека должна принадлежать образцу запуска."})

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


# Добавление через связь многие-ко-многим требует отдельной проверки перед записью.
@receiver(m2m_changed, sender=JobLibrary)
def validate_job_libraries(sender, instance, action, reverse, model, pk_set, using, **kwargs):
    if (
        action == "pre_add"
        and model.objects.using(using)
        .filter(pk__in=pk_set)
        .exclude(sample_id=instance.sample_id)
        .exists()
    ):
        raise ValidationError("Все библиотеки должны принадлежать образцу запуска.")


class JobFile(RegistryModel):
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="files")
    role = models.CharField(max_length=32)
    path = models.TextField()
    identity = models.CharField(max_length=160)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "role"], name="job_file_role")]


class CNVAnalysis(RegistryModel):
    job = models.OneToOneField(Job, on_delete=models.PROTECT, related_name="cnv_analysis")
    assembly = models.CharField(max_length=32)
    scope = models.CharField(max_length=200)
    bin_size = models.PositiveIntegerField()
    caller_version = models.CharField(max_length=64)
    parameters = models.JSONField(default=dict, blank=True)
    parameters_sha256 = models.CharField(max_length=64, default="")
    fingerprint = models.CharField(max_length=64, unique=True)
    schema_version = models.PositiveSmallIntegerField()
    tsv_sha256 = models.CharField(max_length=64)
    vcf_sha256 = models.CharField(max_length=64)
    record_count = models.PositiveIntegerField()
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(bin_size__gte=1), name="cnv_positive_bin"),
        ]


class CNVCall(RegistryModel):
    class Type(models.TextChoices):
        DEL = "DEL", "Делеция"
        DUP = "DUP", "Дупликация"

    analysis = models.ForeignKey(CNVAnalysis, on_delete=models.PROTECT, related_name="calls")
    chrom = models.CharField(max_length=64)
    start = models.PositiveBigIntegerField()
    end = models.PositiveBigIntegerField()
    cnv_type = models.CharField(max_length=3, choices=Type.choices)
    rd_ratio = models.FloatField()
    metrics = models.JSONField(default=dict, blank=True)

    @property
    def size_bp(self) -> int:
        return self.end - self.start + 1  # ty: ignore[unsupported-operator]

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(start__gte=1, end__gte=models.F("start")),
                name="cnv_valid_interval",
            ),
            models.CheckConstraint(
                condition=models.Q(cnv_type__in=["DEL", "DUP"]), name="cnv_valid_type"
            ),
            models.CheckConstraint(condition=models.Q(rd_ratio__gte=0), name="cnv_nonnegative_rd"),
            models.UniqueConstraint(
                fields=["analysis", "chrom", "start", "end", "cnv_type"], name="cnv_unique_call"
            ),
        ]
        indexes = [models.Index(fields=["analysis", "cnv_type"], name="cnv_analysis_type_idx")]


# Храним координаты в системе VCF с отсчётом от 1.
class Coordinate(RegistryModel):
    assembly = models.CharField(max_length=32)
    contig = models.CharField(max_length=64)
    position = models.PositiveBigIntegerField()
    ref = models.CharField(max_length=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assembly", "contig", "position"], name="coordinate"),
            models.CheckConstraint(condition=models.Q(position__gte=1), name="one_based_position"),
        ]


class Allele(RegistryModel):
    coordinate = models.ForeignKey(Coordinate, on_delete=models.PROTECT)
    base = models.CharField(max_length=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["coordinate", "base"], name="coordinate_allele")
        ]


class Genotype(RegistryModel):
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="genotypes")
    sample = models.ForeignKey(Sample, on_delete=models.PROTECT)
    coordinate = models.ForeignKey(Coordinate, on_delete=models.PROTECT)
    allele1 = models.ForeignKey(Allele, on_delete=models.PROTECT, related_name="+")
    allele2 = models.ForeignKey(Allele, on_delete=models.PROTECT, related_name="+")
    phased = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["job", "coordinate"], name="job_coordinate"),
        ]

    def clean(self):
        if self.job_id and self.sample_id and self.job.sample_id != self.sample_id:  # ty: ignore[missing-attribute]
            raise ValidationError({"sample": "Образец должен совпадать с образцом запуска."})
        if self.coordinate_id and self.allele1_id and self.allele2_id:
            if {self.allele1.coordinate_id, self.allele2.coordinate_id} != {self.coordinate_id}:  # ty: ignore[missing-attribute]
                raise ValidationError("Аллели должны относиться к координате генотипа.")
            # Целевой референсный генотип фиксируется в доказательстве прогноза.
            if self.allele1.base == self.allele2.base == self.coordinate.ref:  # ty: ignore[missing-attribute]
                raise ValidationError("Референсный генотип не сохраняется в выборку.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


class Phenotype(RegistryModel):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=180)


class Trait(RegistryModel):
    phenotype = models.ForeignKey(Phenotype, on_delete=models.PROTECT)
    marker = models.SlugField(unique=True)
    name = models.CharField(max_length=180)

    def __str__(self):
        return self.name


class Prediction(RegistryModel):
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="predictions")
    trait = models.ForeignKey(Trait, on_delete=models.PROTECT)
    coordinate = models.ForeignKey(Coordinate, on_delete=models.PROTECT)
    source = models.ForeignKey(JobFile, on_delete=models.PROTECT, null=True, blank=True)
    rule_version = models.CharField(max_length=32)
    outcome = models.CharField(max_length=120)
    reason = models.CharField(max_length=250, blank=True, default="")
    # Сохраняем исходные данные записи или блока, на которых основан прогноз.
    evidence = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["job", "trait", "rule_version"], name="job_trait_rule")
        ]

    def clean(self):
        # Источник прогноза должен относиться к тому же запуску.
        if self.source_id and self.job_id and self.source.job_id != self.job_id:  # ty: ignore[missing-attribute]
            raise ValidationError({"source": "Источник должен принадлежать этому запуску."})

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)
