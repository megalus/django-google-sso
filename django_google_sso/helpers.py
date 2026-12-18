import posixpath
import re
from urllib.parse import quote, unquote, urlsplit

from django.http import HttpRequest
from django.urls import reverse

from django_google_sso import conf

_SAFE_PATH_CHARS = "/:@!$&'()*+,;=-._~"
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _normalize_url_path(path: str) -> str:
    """Normalize a URL path for safe classification and comparison."""
    path = unquote(path).replace("\\", "/")
    if not path.startswith("/"):
        path = f"/{path}"
    normalized = posixpath.normpath(path)
    if normalized in ("", "."):
        normalized = "/"
    # posixpath preserves a leading double slash, which browsers interpret as
    # a protocol-relative URL. Always collapse it to a single slash.
    while normalized.startswith("//"):
        normalized = normalized[1:]
    if path.endswith("/") and normalized != "/" and not normalized.endswith("/"):
        normalized += "/"
    return normalized


def sanitize_next_url(url: str | None) -> str | None:
    """Extract a safe local path from an untrusted `next` URL or path.

    External hosts and schemes are discarded, keeping only the path component.
    Returns None when no safe local path can be extracted.
    """
    if not url:
        return None

    decoded = unquote(url)
    if any(ord(char) < 32 or ord(char) == 127 for char in decoded):
        return None

    candidate = decoded.strip().replace("\\", "/")
    if not candidate:
        return None

    if candidate.startswith("/"):
        parsed = urlsplit(candidate)
    elif _SCHEME_RE.match(candidate):
        parsed = urlsplit(candidate)
        if parsed.scheme.lower() not in {"http", "https"}:
            return None
    else:
        parsed = urlsplit(f"//{candidate}")

    path = parsed.path
    if not path or not path.startswith("/"):
        return None

    normalized = _normalize_url_path(path)
    if not normalized.startswith("/") or normalized.startswith("//"):
        return None
    return quote(normalized, safe=_SAFE_PATH_CHARS)


def is_admin_url(path: str | None, request: HttpRequest) -> bool:
    """Return whether a URL path belongs to the configured admin route."""
    if not path:
        return False

    admin_route = conf.SSO_ADMIN_ROUTE
    if callable(admin_route):
        admin_route = admin_route(request)

    admin_path = _normalize_url_path(reverse(admin_route))
    if admin_path == "/":
        return True

    target_path = _normalize_url_path(path)
    admin_prefix = admin_path.rstrip("/")
    return target_path == admin_prefix or target_path.startswith(f"{admin_prefix}/")


def is_admin_path(request: HttpRequest) -> bool:
    """Check if the request path or its next destination is for the admin.

    This function checks if the current request path starts with the admin route
    defined in the settings. It also checks the 'next' parameter in the GET request
    and the 'sso_next_url' in the session to determine if the next destination is
    the admin interface.

    """
    next_param = request.GET.get("next")
    next_path = sanitize_next_url(next_param) if next_param else None

    return (
        is_admin_url(request.path, request)
        or (next_path is not None and is_admin_url(next_path, request))
        or is_admin_url(request.session.get("sso_next_url"), request)
    )


def is_page_path(request: HttpRequest) -> bool:
    return not is_admin_path(request)
