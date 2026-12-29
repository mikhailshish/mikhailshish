import hashlib
import hmac
import json
from functools import wraps

from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpRequest, JsonResponse
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .cnv import CNVConflict, ImportMetadata, InvalidCNV, import_analysis
from .models import CNVAnalysis, Sample


def require_import_token(view):
    @wraps(view)
    def authorized(request: HttpRequest, *args, **kwargs):
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        expected = settings.CNV_IMPORT_TOKEN_SHA256
        invalid = (
            scheme.lower() != "bearer"
            or not token
            or not expected
            or not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), expected)
        )
        if invalid:
            return JsonResponse(
                {"error": "Bearer token required"},
                status=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = User.objects.filter(username=settings.CNV_IMPORT_USER, is_active=True).first()
        if user is None or not user.has_perm("registry.add_cnvanalysis"):
            return JsonResponse({"error": "CNV import permission required"}, status=403)
        return view(request, *args, **kwargs)

    return authorized


def import_response(analysis: CNVAnalysis, created: bool) -> JsonResponse:
    return JsonResponse(
        {
            "analysis_id": analysis.pk,
            "analysis_key": analysis.job.key,  # ty: ignore[missing-attribute]
            "created": created,
            "record_count": analysis.record_count,
            "tsv_sha256": analysis.tsv_sha256,
            "url": reverse("cnv_detail", args=[analysis.pk]),
        },
        status=201 if created else 200,
    )


# This endpoint authenticates only with a service token and never uses a browser session.
@csrf_exempt
@require_POST
@require_import_token
def upload(request: HttpRequest) -> JsonResponse:
    if request.content_type != "application/json":
        return JsonResponse({"error": "Expected application/json"}, status=400)
    limit = settings.CNV_IMPORT_MAX_BYTES
    body = request.read(limit + 1)
    if len(body) > limit:
        return JsonResponse({"error": "CNV import request exceeds the byte limit"}, status=413)
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return JsonResponse({"error": "Invalid UTF-8 JSON request"}, status=400)
    if not isinstance(envelope, dict) or not isinstance(envelope.get("tsv"), str):
        return JsonResponse({"error": "Expected metadata object and TSV string"}, status=400)
    try:
        metadata = ImportMetadata.parse(envelope.get("metadata"))
        analysis, created = import_analysis(metadata, envelope["tsv"])
    except (InvalidCNV, UnicodeEncodeError) as error:
        return JsonResponse({"error": str(error)}, status=400)
    except Sample.DoesNotExist:  # ty: ignore[missing-attribute]
        return JsonResponse({"error": "Sample not found"}, status=404)
    except CNVConflict as error:
        return JsonResponse({"error": str(error)}, status=409)
    return import_response(analysis, created)


@require_GET
@require_import_token
def status(request: HttpRequest, key: str) -> JsonResponse:
    analysis = CNVAnalysis.objects.select_related("job").filter(job__key=key).first()
    if analysis is None:
        return JsonResponse({"error": "Analysis not found"}, status=404)
    return import_response(analysis, False)
