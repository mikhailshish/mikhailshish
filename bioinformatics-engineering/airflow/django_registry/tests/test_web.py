import secrets

import pytest
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from registry.models import Genotype, Pipeline, Prediction, Sample
from registry.traits import UNKNOWN


@pytest.fixture
def users(db):
    call_command("setup_roles")
    call_command("setup_roles")
    reader_group = Group.objects.get(name="Читатели реестра")
    editor_group = Group.objects.get(name="Редакторы реестра")
    assert set(reader_group.permissions.values_list("codename", flat=True)) == {"view_sample"}
    assert set(editor_group.permissions.values_list("codename", flat=True)) == {
        "view_sample",
        "change_sample",
    }
    reader = User.objects.create_user(username="reader", password=secrets.token_urlsafe(24))
    editor = User.objects.create_user(username="editor", password=secrets.token_urlsafe(24))
    reader.groups.add(reader_group)
    editor.groups.add(editor_group)
    return reader, editor


def test_overview_search_and_provenance(client, users, imported):
    client.force_login(users[0])
    dashboard = client.get(reverse("dashboard"))
    assert dashboard.status_code == 200 and dashboard.context["jobs"] == 2
    assert "Не определено" in dashboard.content.decode()
    assert "<meter" in dashboard.content.decode()
    pipeline = Pipeline.objects.get()
    page = client.get(
        reverse("sample_list"), {"q": "s1", "project": "demo", "pipeline": pipeline.pk}
    )
    assert page.status_code == 200 and len(page.context["page"]) == 1
    sample = page.context["page"][0]
    assert sample.code == "S1"
    detail = client.get(reverse("sample_detail", args=[sample.pk]))
    assert detail.status_code == 200
    assert "library.bam" in detail.content.decode()
    job = client.get(reverse("job_detail", args=["s1"]))
    assert job.status_code == 200
    for text in ("rs17822931", "rs4988235", "Референсный блок", "MIN_DP", "30×", "1.10.0"):
        assert text in job.content.decode()
    assert client.get(reverse("job_detail", args=["absent"])).status_code == 404


def test_overview_filters_real_predictions_and_preserves_totals(client, users, imported):
    client.force_login(users[0])
    prediction = Prediction.objects.get(job__key="s1", trait__marker="rs17822931")
    prediction.outcome = UNKNOWN
    prediction.save(update_fields=["outcome"])
    url = reverse("dashboard")

    all_outcomes = client.get(url)
    assert all_outcomes.context["prediction_total"] == all_outcomes.context["plotted_total"] == 4
    assert [job.key for job in all_outcomes.context["recent_jobs"]] == ["s2", "s1"]

    earwax = client.get(url, {"marker": "rs17822931"})
    assert earwax.context["prediction_total"] == 4
    assert earwax.context["plotted_total"] == 2
    assert earwax.context["rows"] == [
        {"outcome": "Сухой тип", "count": 1},
        {"outcome": UNKNOWN, "count": 1},
    ]
    assert 'href="?marker=rs17822931" aria-current="true"' in earwax.content.decode()

    lactase = client.get(url, {"marker": "rs4988235"})
    assert lactase.context["rows"][-1] == {"outcome": UNKNOWN, "count": 0}
    assert "Сухой тип" not in lactase.content.decode()

    invalid = client.get(url, {"marker": "unexpected"})
    assert invalid.context["rows"] == all_outcomes.context["rows"]
    assert invalid.context["selected_marker"] == ""


def test_dashboard_empty_state_keeps_unknown_row(client, users):
    client.force_login(users[0])
    response = client.get(reverse("dashboard"), {"marker": "rs17822931"})
    assert response.status_code == 200 and response.context["plotted_total"] == 0
    assert response.context["rows"] == [{"outcome": UNKNOWN, "count": 0}]
    assert response.context["maximum"] == 1
    assert "Импортированных запусков пока нет" in response.content.decode()


def test_job_provenance_chain_and_evidence_details(client, users, imported):
    client.force_login(users[0])
    response = client.get(reverse("job_detail", args=["s1"]))
    assert response.status_code == 200
    html = response.content.decode()
    assert html.count('<details class="evidence">') == 2
    assert html.count("Доказательство и источник") == 2
    for anchor in ("genotypes", "selected-libraries", "job-files", "predictions"):
        assert f'href="#{anchor}"' in html and f'id="{anchor}"' in html
    assert reverse("sample_detail", args=[Sample.objects.get(code="S1").pk]) in html
    assert all(
        text in html
        for text in (
            "Порог ≥ 20",
            "Порог ≥ 8",
            "Референсный блок",
            "GQ",
            "Качество генотипа",
            "Глубина чтения",
            "MIN_DP",
            "Минимальная глубина блока",
        )
    )


def test_job_contig_chart_filters_only_the_genotype_table(client, users, imported):
    client.force_login(users[0])
    url = reverse("job_detail", args=["s1"])
    response = client.get(url, {"contig": "chr16"})
    assert response.status_code == 200 and response.context["selected_contig"] == "chr16"
    # Счётчики диаграммы включают все контиги, хотя таблица уже отфильтрована.
    assert response.context["contig_counts"] == [
        {"coordinate__contig": "chr16", "count": 2},
        {"coordinate__contig": "chr1", "count": 1},
    ]
    assert [gt.coordinate.contig for gt in response.context["genotypes"]] == ["chr16", "chr16"]
    html = response.content.decode()
    assert 'href="?contig=chr16#genotypes" aria-current="true"' in html
    assert "Генотипы на chr16" in html and "rs4988235" in html

    invalid = client.get(url, {"contig": "unexpected"})
    assert invalid.context["selected_contig"] == ""
    assert len(invalid.context["genotypes"]) == 3

    Genotype.objects.filter(job__key="s1").delete()
    empty = client.get(url)
    assert empty.context["contig_counts"] == []
    assert "В выборке нет подходящих генотипов" in empty.content.decode()


def test_pagination_bad_filter_and_empty_state(client, users, imported):
    client.force_login(users[0])
    participant = Sample.objects.get(code="S1").participant
    Sample.objects.bulk_create(
        [Sample(participant=participant, code=f"X{i:02}") for i in range(22)]
    )
    page = client.get(reverse("sample_list"), {"q": "X", "page": 2})
    assert [sample.code for sample in page.context["page"]] == ["X20", "X21"]
    assert "q=X&amp;page=1" in page.content.decode()
    response = client.get(reverse("sample_list"), {"pipeline": "²"})
    assert response.status_code == 200
    assert "Образцы по заданным фильтрам отсутствуют" in response.content.decode()


def test_authenticated_roles_forms_and_csrf(client, users, imported):
    sample = Sample.objects.get(code="S1")
    url = reverse("sample_edit", args=[sample.pk])
    assert client.get(reverse("dashboard")).url.startswith(reverse("login"))
    denied = User.objects.create_user(username="unauthorised")
    client.force_login(denied)
    assert client.get(reverse("dashboard")).status_code == 403
    client.force_login(users[0])
    assert client.post(url, {"description": "changed"}).status_code == 403
    sample.refresh_from_db()
    assert not sample.description
    # Включаем реальную проверку CSRF, которая отключена в тестовом клиенте по умолчанию.
    secure = Client(enforce_csrf_checks=True)
    secure.force_login(users[1])
    assert secure.post(url, {"description": "blocked"}).status_code == 403
    secure.get(url)
    token = secure.cookies["csrftoken"].value
    invalid = secure.post(url, {"description": "x" * 2001, "csrfmiddlewaretoken": token})
    assert invalid.context["form"].errors.get("description")
    updated = secure.post(url, {"description": "Сохранено", "csrfmiddlewaretoken": token})
    assert updated.url == reverse("sample_detail", args=[sample.pk])
    sample.refresh_from_db()
    assert sample.description == "Сохранено"


def test_admin_keeps_stable_identifiers(client, imported):
    root = User.objects.create_superuser("root", password=secrets.token_urlsafe(24))
    client.force_login(root)
    sample = Sample.objects.get(code="S1")
    change_url = reverse("admin:registry_sample_change", args=[sample.pk])
    response = client.get(change_url)
    assert {"code", "participant"} <= set(response.context["adminform"].readonly_fields)
    result = client.post(change_url, {"code": "changed", "description": "admin update"})
    assert result.status_code == 302
    sample.refresh_from_db()
    assert sample.code == "S1" and sample.description == "admin update"
    assert client.get(reverse("admin:registry_sample_delete", args=[sample.pk])).status_code == 403
