import pytest
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.urls import reverse

from django_google_sso import helpers
from django_google_sso.main import GoogleAuth
from django_google_sso.tests.conftest import SECRET_PATH
from django_google_sso.utils import show_credential

ROUTE_NAME = "django_google_sso:oauth_callback"


pytestmark = pytest.mark.django_db(transaction=True)


def test_start_login(client, mocker):
    # Arrange
    flow_mock = mocker.patch.object(GoogleAuth, "flow")
    flow_mock.authorization_url.return_value = ("https://foo/bar", "foo")

    # Act
    url = reverse("django_google_sso:oauth_start_login") + "?next=/secret/"
    response = client.get(url)

    # Assert
    assert response.status_code == 302
    assert client.session["sso_next_url"] == SECRET_PATH
    assert client.session["sso_state"] == "foo"


def test_start_login_none_next_param(client, mocker):
    # Arrange
    flow_mock = mocker.patch.object(GoogleAuth, "flow")
    flow_mock.authorization_url.return_value = ("https://foo/bar", "foo")
    helper_mock = mocker.patch.object(helpers, "is_admin_path")
    helper_mock.return_value = {"next_url": "secret"}

    # Act
    url = reverse("django_google_sso:oauth_start_login")
    response = client.get(url)

    # Assert
    assert response.status_code == 302
    assert client.session["sso_next_url"] == reverse("secret")
    assert client.session["sso_state"] == "foo"


@pytest.mark.parametrize(
    "test_parameter",
    [
        "bad-domain.com/secret/",
        "www.bad-domain.com/secret/",
        "//bad-domain.com/secret/",
        "http://bad-domain.com/secret/",
        "https://malicious.example.com/secret/",
        "/\\bad-domain.com/secret/",
        "/%5Cbad-domain.com/secret/",
        "/admin/../secret/",
        "//bad-domain.com/%2e%2e/secret/",
    ],
)
def test_exploit_redirect(client, mocker, test_parameter):
    # Arrange
    flow_mock = mocker.patch.object(GoogleAuth, "flow")
    flow_mock.authorization_url.return_value = ("https://foo/bar", "foo")

    # Act
    url = reverse("django_google_sso:oauth_start_login") + f"?next={test_parameter}"
    response = client.get(url)

    # Assert
    assert response.status_code == 302
    stored_path = client.session["sso_next_url"]
    assert stored_path == SECRET_PATH
    assert not stored_path.startswith("//")
    assert "\\" not in stored_path
    assert client.session["sso_state"] == "foo"


def test_google_sso_disabled(settings, client):
    # Arrange
    settings.GOOGLE_SSO_ENABLED = False

    # Act
    response = client.get(reverse(ROUTE_NAME))

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert "Google SSO not enabled." in [
        m.message for m in get_messages(response.wsgi_request)
    ]


def test_missing_code(client):
    # Act
    response = client.get(reverse(ROUTE_NAME))

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert "Authorization Code not received from SSO." in [
        m.message for m in get_messages(response.wsgi_request)
    ]


@pytest.mark.parametrize("querystring", ["?code=1234", "?code=1234&state=bad_dog"])
def test_bad_state(client, querystring):
    # Arrange
    session = client.session
    session.update({"sso_state": "good_dog"})
    session.save()

    # Act
    url = reverse(ROUTE_NAME) + querystring
    response = client.get(url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert "State Mismatch. Time expired?" in [
        m.message for m in get_messages(response.wsgi_request)
    ]


def test_invalid_email(client_with_session, settings, callback_url):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = ["foobar.com"]

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert (
        "Email address not allowed: foo@example.com. Please contact your administrator."
        in [m.message for m in get_messages(response.wsgi_request)]
    )


@pytest.mark.parametrize(
    "next_url",
    ["/admin", "/admin/../admin/", "/admin/%2e%2e/admin/"],
)
def test_admin_enabled_false_blocks_equivalent_admin_paths(
    client_with_session, settings, callback_url, next_url
):
    # Arrange
    settings.GOOGLE_SSO_ADMIN_ENABLED = False
    settings.GOOGLE_SSO_PAGES_ENABLED = True
    session = client_with_session.session
    session["sso_next_url"] = next_url
    session.save()

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert "Google SSO not enabled for Admin." in [
        m.message for m in get_messages(response.wsgi_request)
    ]


def test_pages_disabled_blocks_admin_path_traversal(
    client_with_session, settings, callback_url
):
    # Arrange
    settings.GOOGLE_SSO_ADMIN_ENABLED = True
    settings.GOOGLE_SSO_PAGES_ENABLED = False
    session = client_with_session.session
    session["sso_next_url"] = "/admin/../secret/"
    session.save()

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert "Google SSO not enabled for Pages." in [
        m.message for m in get_messages(response.wsgi_request)
    ]


@pytest.mark.parametrize(
    "next_url, expected_message",
    [
        ("/admin/", "Google SSO not enabled for Admin."),
        ("/secret/", "Google SSO not enabled for Pages."),
    ],
)
def test_admin_enabled_false_with_unset_pages_blocks_all(
    client_with_session, settings, callback_url, next_url, expected_message
):
    # Arrange
    settings.GOOGLE_SSO_ADMIN_ENABLED = False
    settings.GOOGLE_SSO_PAGES_ENABLED = None
    session = client_with_session.session
    session["sso_next_url"] = next_url
    session.save()

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert expected_message in [m.message for m in get_messages(response.wsgi_request)]


def test_callback_consumes_state_and_code_verifier(client_with_session, callback_url):
    # Arrange
    session = client_with_session.session
    session["sso_code_verifier"] = "verifier"
    session.save()

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 1
    assert "sso_state" not in response.wsgi_request.session
    assert "sso_code_verifier" not in response.wsgi_request.session


def test_show_credential_redacts_value():
    assert show_credential("sensitive-value") == "[REDACTED]"


def test_token_error_does_not_log_credentials(
    client_with_session, settings, callback_url, mocker
):
    # Arrange
    settings.GOOGLE_SSO_CLIENT_SECRET = "s3cr3t-client-value"
    GoogleAuth.flow.fetch_token.side_effect = Exception("token failed")
    debug_mock = mocker.patch("django_google_sso.views.logger.debug")

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    logged_messages = " ".join(str(call) for call in debug_mock.call_args_list)
    assert "s3cr3t-client-value" not in logged_messages
    assert "s3cr3t" not in logged_messages


def test_verified_outside_allowed_domain_is_rejected(
    client_with_session, settings, callback_url, google_response
):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = ["corp.example"]
    google_response["email"] = "outsider@gmail.com"
    google_response["email_verified"] = True

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert response.wsgi_request.user.is_authenticated is False
    assert (
        "Email address not allowed: outsider@gmail.com. "
        "Please contact your administrator."
        in [m.message for m in get_messages(response.wsgi_request)]
    )


def test_inactive_user(client_with_session, callback_url, google_response):
    # Arrange
    User.objects.create(
        username=google_response["email"],
        email=google_response["email"],
        is_active=False,
    )

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 1
    assert User.objects.get(email=google_response["email"]).is_active is False


def test_new_user_login(client_with_session, callback_url):
    # Arrange

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 1
    assert response.url == SECRET_PATH
    assert response.wsgi_request.user.is_authenticated is True


def test_existing_user_login(client_with_session, settings, google_response, callback_url):
    # Arrange
    existing_user = User.objects.create(
        username=google_response["email"],
        email=google_response["email"],
        is_active=True,
    )

    settings.GOOGLE_SSO_AUTO_CREATE_USERS = False

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 1
    assert response.url == SECRET_PATH
    assert response.wsgi_request.user.is_authenticated is True
    assert response.wsgi_request.user.email == existing_user.email


def test_missing_user_login(client_with_session, settings, google_response, callback_url):
    # Arrange
    settings.GOOGLE_SSO_AUTO_CREATE_USERS = False

    # Act
    response = client_with_session.get(callback_url)

    # Assert
    assert response.status_code == 302
    assert User.objects.count() == 0
    assert response.url == "/"
    assert response.wsgi_request.user.is_authenticated is False
