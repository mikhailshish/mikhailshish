from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth.LoginView.as_view(template_name="registry/login.html"), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    # Маршруты реестра делегируются приложению registry.
    path("", include("registry.urls")),
]
