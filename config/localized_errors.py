from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views import csrf, defaults


def permission_denied(request, exception):
    if request.LANGUAGE_CODE != "zh-hans":
        return defaults.permission_denied(request, exception)
    return render(request, "public/request_error.html", {
        "page_title": _("Permission denied"),
        "detail": _("You do not have permission to access this page."),
    }, status=403)


def page_not_found(request, exception):
    if request.LANGUAGE_CODE != "zh-hans":
        return defaults.page_not_found(request, exception)
    return render(request, "public/request_error.html", {
        "page_title": _("Page not found"),
        "detail": _("The page you requested could not be found."),
    }, status=404)


def csrf_failure(request, reason=""):
    if request.LANGUAGE_CODE != "zh-hans":
        return csrf.csrf_failure(request, reason=reason)
    return render(request, "public/request_error.html", {
        "page_title": _("Permission denied"),
        "detail": _("Your request could not be verified. Reload the page and try again."),
    }, status=403)
