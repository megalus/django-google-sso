import pytest

from django_google_sso.helpers import is_admin_url, sanitize_next_url


@pytest.mark.parametrize(
    "url, expected",
    [
        ("/secret/", "/secret/"),
        ("bad-domain.com/secret/", "/secret/"),
        ("https://evil.com/secret/", "/secret/"),
        ("/\\evil.com/secret/", "/secret/"),
        ("/%5Cevil.com/secret/", "/secret/"),
        ("/admin/../secret/", "/secret/"),
        ("/admin/%2e%2e/secret/", "/secret/"),
        ("/safe path/", "/safe%20path/"),
        ("//evil.com", None),
        ("https://evil.com", None),
        ("javascript:alert(1)", None),
        ("/%0d%0aLocation:https://evil.com", None),
        ("", None),
        (None, None),
    ],
)
def test_sanitize_next_url(url, expected):
    assert sanitize_next_url(url) == expected


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/admin/", True),
        ("/admin", True),
        ("/admin/login/", True),
        ("/admin/../admin/", True),
        ("/admin/%2e%2e/admin/", True),
        ("/admin/../secret/", False),
        ("/administrator/", False),
        ("//evil.com/admin/", False),
        ("/secret/", False),
        ("", False),
        (None, False),
    ],
)
def test_is_admin_url(path, expected, rf):
    request = rf.get("/")
    assert is_admin_url(path, request) is expected
