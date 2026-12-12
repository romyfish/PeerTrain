from accounts import views as account_views
from django.contrib import admin
from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path
from django.views.i18n import JavaScriptCatalog


urlpatterns = [
    path("register/admin/", account_views.admin_register_view, name="admin_register"),
    path("django-admin/", admin.site.urls),
    path("", include("training.research_urls")),
] + i18n_patterns(
    path("", include("accounts.urls")),
    path("", include("training.urls")),
    path("jsi18n/", JavaScriptCatalog.as_view(), name="javascript_catalog"),
    prefix_default_language=False,
)

handler403 = "config.localized_errors.permission_denied"
handler404 = "config.localized_errors.page_not_found"
