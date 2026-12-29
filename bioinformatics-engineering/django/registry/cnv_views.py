from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db.models import Case, When
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from .cnv import GRCH38_LENGTHS
from .models import CNVAnalysis, CNVCall, Sample


def metric_groups(metrics):
    groups = {name: [] for name in ("Качество", "E-value", "Границы CNVpytor", "Другие метрики")}
    for name, value in sorted(metrics.items(), key=lambda item: item[0].casefold()):
        key = name.casefold()
        if key in {"q0", "pn", "dg"}:
            group = "Качество"
        elif key.startswith("e_value_"):
            group = "E-value"
        elif key in {"caller_end", "caller_size_bp"}:
            group = "Границы CNVpytor"
        else:
            group = "Другие метрики"
        exact = "" if value is None else str(value)
        display = format(value, ".5g") if isinstance(value, float) else exact or "—"
        groups[group].append((name, display, exact))
    return [(name, items) for name, items in groups.items() if items]


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def analysis_list(request):
    all_analyses = CNVAnalysis.objects.select_related(
        "job__sample__participant__project", "job__pipeline"
    )
    sample_pk = request.GET.get("sample", "")
    if sample_pk:
        all_analyses = (
            all_analyses.filter(job__sample_id=sample_pk)
            if sample_pk.isascii() and sample_pk.isdecimal() and len(sample_pk) < 19
            else all_analyses.none()
        )
    page = Paginator(all_analyses.order_by("-imported_at", "-pk"), 20).get_page(
        request.GET.get("page")
    )
    return render(
        request,
        "registry/cnv_list.html",
        {
            "page": page,
            "samples": Sample.objects.filter(jobs__cnv_analysis__isnull=False)
            .select_related("participant__project")
            .distinct()
            .order_by("code", "pk"),
            "sample_pk": sample_pk,
        },
    )


@require_safe
@login_required
@permission_required("registry.view_sample", raise_exception=True)
def analysis_detail(request, pk):
    analysis = get_object_or_404(
        CNVAnalysis.objects.select_related("job__sample__participant__project", "job__pipeline"),
        pk=pk,
    )
    calls = CNVCall.objects.filter(analysis=analysis)
    chrom = request.GET.get("chrom", "")
    cnv_type = request.GET.get("type", "")
    present = set(calls.values_list("chrom", flat=True).distinct())
    chromosomes = [name for name in GRCH38_LENGTHS if name in present]
    if chrom in present:
        calls = calls.filter(chrom=chrom)
    if cnv_type in CNVCall.Type.values:
        calls = calls.filter(cnv_type=cnv_type)
    chrom_order = Case(
        *[When(chrom=name, then=rank) for rank, name in enumerate(chromosomes)],
        default=len(chromosomes),
    )
    page = Paginator(calls.order_by(chrom_order, "start", "end", "cnv_type", "pk"), 50).get_page(
        request.GET.get("page")
    )
    filters = request.GET.copy()
    filters.pop("page", None)
    return render(
        request,
        "registry/cnv_detail.html",
        {
            "analysis": analysis,
            "page": page,
            "call_rows": [(call, metric_groups(call.metrics)) for call in page],
            "chromosomes": chromosomes,
            "chrom_choice": chrom,
            "type_choice": cnv_type,
            "types": CNVCall.Type.choices,
            "filters": filters.urlencode(),
        },
    )
