from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from .forms import SampleForm
from .models import Job, Pipeline, Prediction, Project, Sample
from .traits import MARKERS, RULE_VERSION, UNKNOWN
from .variants import MIN_DEPTH, MIN_GQ


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def dashboard(request):
    markers = {marker.rsid: marker.name for marker in MARKERS}
    marker = request.GET.get("marker", "")
    predictions = Prediction.objects.filter(rule_version=RULE_VERSION)
    if marker in markers:
        predictions = predictions.filter(trait__marker=marker)
    else:
        marker = ""
    rows = list(
        predictions.exclude(outcome=UNKNOWN)
        .values("outcome")
        .annotate(count=Count("pk"))
        .order_by("-count", "outcome")
    )
    # Категория «Не определено» присутствует на диаграмме и при нулевом числе результатов.
    unknown_count = predictions.filter(outcome=UNKNOWN).count()
    rows.append({"outcome": UNKNOWN, "count": unknown_count})
    plotted_total = sum(row["count"] for row in rows)
    recent_jobs = Job.objects.select_related("sample", "pipeline").order_by("-pk")[:5]
    return render(
        request,
        "registry/dashboard.html",
        {
            "total": Sample.objects.count(),
            "jobs": Job.objects.count(),
            "prediction_total": Prediction.objects.filter(rule_version=RULE_VERSION).count(),
            "markers": markers,
            "selected_marker": marker,
            "rows": rows,
            "unknown": UNKNOWN,
            "plotted_total": plotted_total,
            "maximum": max(row["count"] for row in rows) or 1,
            "recent_jobs": recent_jobs,
        },
    )


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def sample_list(request):
    query = request.GET.get("q", "").strip()
    project = request.GET.get("project", "")
    pipeline = request.GET.get("pipeline", "")
    samples = Sample.objects.select_related("participant__project").order_by("code", "pk")
    if query:
        samples = samples.filter(Q(code__icontains=query) | Q(participant__code__icontains=query))
    if project:
        samples = samples.filter(participant__project__code=project)
    if pipeline:
        samples = (
            samples.filter(jobs__pipeline_id=pipeline).distinct()
            if pipeline.isdecimal() and len(pipeline) < 19
            else samples.none()
        )
    page = Paginator(samples, 20).get_page(request.GET.get("page"))
    filters = request.GET.copy()
    # При переходе на другую страницу сохраняем поиск и фильтры.
    filters.pop("page", None)
    return render(
        request,
        "registry/sample_list.html",
        {
            "page": page,
            "projects": Project.objects.order_by("code"),
            "pipelines": Pipeline.objects.order_by("name", "version"),
            "query": query,
            "project_choice": project,
            "pipeline_choice": pipeline,
            "filters": filters.urlencode(),
        },
    )


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def sample_detail(request, pk):
    samples = Sample.objects.select_related("participant__project").prefetch_related(
        "libraries__files", "jobs__pipeline"
    )
    return render(
        request, "registry/sample_detail.html", {"sample": get_object_or_404(samples, pk=pk)}
    )


@require_http_methods(["GET", "POST"])
@login_required
@permission_required(("registry.view_sample", "registry.change_sample"), raise_exception=True)
def sample_edit(request, pk):
    sample = get_object_or_404(Sample, pk=pk)
    form = SampleForm(request.POST if request.method == "POST" else None, instance=sample)
    if request.method == "POST" and form.is_valid():
        sample.description = form.cleaned_data["description"]
        # Форма изменяет только текст описания образца.
        sample.save(update_fields=["description"])
        messages.success(request, "Описание сохранено.")
        return redirect("sample_detail", pk=sample.pk)
    return render(request, "registry/sample_edit.html", {"sample": sample, "form": form})


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def job_detail(request, key):
    jobs = Job.objects.select_related("sample__participant__project", "pipeline").prefetch_related(
        "files", "libraries", "pipeline__steps"
    )
    job = get_object_or_404(jobs, key=key)
    sample_calls = job.genotypes.all()
    # Диаграмма считает всю выборку генотипов этого запуска до фильтрации таблицы.
    contig_counts = list(
        sample_calls.values("coordinate__contig")
        .annotate(count=Count("pk"))
        .order_by("-count", "coordinate__contig")
    )
    contig = request.GET.get("contig", "")
    if any(row["coordinate__contig"] == contig for row in contig_counts):
        sample_calls = sample_calls.filter(coordinate__contig=contig)
    else:
        contig = ""
    genotypes = sample_calls.select_related("coordinate", "allele1", "allele2").order_by(
        "coordinate__contig", "coordinate__position"
    )
    # Карточка читает готовые прогнозы текущей версии независимо от фильтра по контигу.
    predictions = (
        job.predictions.filter(rule_version=RULE_VERSION)
        .select_related("trait", "coordinate", "source")
        .order_by("trait__marker")
    )
    return render(
        request,
        "registry/job_detail.html",
        {
            "job": job,
            "genotypes": genotypes,
            "predictions": predictions,
            "unknown": UNKNOWN,
            "min_gq": MIN_GQ,
            "min_depth": MIN_DEPTH,
            "contig_counts": contig_counts,
            "contig_maximum": max((row["count"] for row in contig_counts), default=1),
            "selected_contig": contig,
        },
    )
