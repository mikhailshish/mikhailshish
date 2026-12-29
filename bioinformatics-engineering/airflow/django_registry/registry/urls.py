from django.urls import path

from . import cnv_api, cnv_views, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("samples/", views.sample_list, name="sample_list"),
    path("samples/<int:pk>/", views.sample_detail, name="sample_detail"),
    path("samples/<int:pk>/edit/", views.sample_edit, name="sample_edit"),
    # В адрес карточки запуска подставляется его ключ из манифеста.
    path("jobs/<slug:key>/", views.job_detail, name="job_detail"),
    path("cnv/", cnv_views.analysis_list, name="cnv_list"),
    path("cnv/<int:pk>/", cnv_views.analysis_detail, name="cnv_detail"),
    path("api/v1/cnv/imports/", cnv_api.upload, name="cnv_upload"),
    path("api/v1/cnv/imports/<slug:key>/", cnv_api.status, name="cnv_status"),
]
