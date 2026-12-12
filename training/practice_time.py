"""Choose a display timezone from a locally installed IP database."""

from functools import lru_cache, wraps
from ipaddress import ip_address
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.utils import timezone


@lru_cache(maxsize=1)
def _ip_database(path):
    import maxminddb

    return maxminddb.open_database(path)


def practice_timezone(request):
    if not settings.PRACTICE_GEOIP_DATABASE:
        return None
    address = request.META.get(settings.PRACTICE_CLIENT_IP_HEADER or "REMOTE_ADDR", "")
    try:
        ip = ip_address(address)
    except ValueError:
        return None
    if not ip.is_global:
        return None

    try:
        import maxminddb
    except ImportError:
        return None

    try:
        record = _ip_database(settings.PRACTICE_GEOIP_DATABASE).get(str(ip)) or {}
        if record.get("country", {}).get("iso_code") == "CN":
            return ZoneInfo("Asia/Shanghai")
        name = record.get("location", {}).get("time_zone")
        return ZoneInfo(name) if name else None
    except (OSError, ValueError, ZoneInfoNotFoundError, maxminddb.InvalidDatabaseError):
        return None


def local_practice_time(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        zone = practice_timezone(request)
        request.practice_timezone = zone.key if zone else ""
        with timezone.override(zone):
            return view(request, *args, **kwargs)

    return wrapped
