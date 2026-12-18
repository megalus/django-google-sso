import importlib
from copy import deepcopy

import pytest
from django.contrib.auth.models import User

from django_google_sso import conf
from django_google_sso.main import UserHelper

pytestmark = pytest.mark.django_db


def test_user_email(google_response, callback_request):
    # Act
    helper = UserHelper(google_response, callback_request)

    # Assert
    assert helper.user_info_email == "foo@example.com"


@pytest.mark.parametrize(
    "allowable_domains, expected_result", [(["example.com"], True), ([], False)]
)
def test_email_is_valid(
    google_response, callback_request, allowable_domains, expected_result, settings
):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = allowable_domains
    importlib.reload(conf)

    # Act
    helper = UserHelper(google_response, callback_request)

    # Assert
    assert helper.email_is_valid == expected_result


@pytest.mark.parametrize(
    "email, allowable_domains, overrides, expected_result",
    [
        ("outsider@gmail.com", ["corp.example"], {"email_verified": True}, False),
        ("outsider@gmail.com", ["corp.example"], {"verified_email": True}, False),
        ("outsider@gmail.com", [], {"email_verified": True}, False),
        ("foo@example.com", ["example.com"], {"email_verified": True}, True),
        ("foo@example.com", ["*"], {"verified_email": True}, True),
        ("foo@example.com", ["*"], {"verified_email": False}, False),
    ],
)
def test_email_is_valid_checks_domain_and_verification(
    email,
    allowable_domains,
    overrides,
    expected_result,
    google_response,
    callback_request,
    settings,
):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = allowable_domains
    google_response["email"] = email
    google_response.update(overrides)
    helper = UserHelper(google_response, callback_request)

    # Act
    result = helper.email_is_valid

    # Assert
    assert result is expected_result


@pytest.mark.parametrize("verification_key", ["email_verified", "verified_email"])
def test_email_is_valid_rejects_unverified_allowed_domain(
    verification_key, google_response, callback_request, settings
):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = ["example.com"]
    google_response[verification_key] = False
    helper = UserHelper(google_response, callback_request)

    # Act
    result = helper.email_is_valid

    # Assert
    assert result is False


def test_email_is_valid_rejects_missing_verification(
    google_response, callback_request, settings
):
    # Arrange
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = ["example.com"]
    del google_response["verified_email"]
    helper = UserHelper(google_response, callback_request)

    # Act
    result = helper.email_is_valid

    # Assert
    assert result is False


@pytest.mark.parametrize(
    "existing_username, existing_email",
    [
        ("admin-other", "admin@other.com"),
        ("admin-subdomain", "admin@sub.example.com"),
        ("admin-blank", ""),
    ],
)
def test_first_superuser_not_promoted_when_superuser_exists(
    existing_username,
    existing_email,
    google_response,
    callback_request,
    settings,
):
    # Arrange
    settings.GOOGLE_SSO_AUTO_CREATE_FIRST_SUPERUSER = True
    settings.GOOGLE_SSO_ALLOWABLE_DOMAINS = ["example.com"]
    User.objects.create(
        username=existing_username,
        email=existing_email,
        is_superuser=True,
        is_staff=True,
    )

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.is_superuser is False
    assert user.is_staff is False


@pytest.mark.parametrize("auto_create_super_user", [True, False])
def test_get_or_create_user(
    auto_create_super_user, google_response, callback_request, settings
):
    # Arrange
    settings.GOOGLE_SSO_AUTO_CREATE_FIRST_SUPERUSER = auto_create_super_user
    importlib.reload(conf)

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.first_name == google_response["given_name"]
    assert user.last_name == google_response["family_name"]
    assert user.username == google_response["email"]
    assert user.email == google_response["email"]
    assert user.is_active is True
    assert user.is_staff == auto_create_super_user
    assert user.is_superuser == auto_create_super_user


@pytest.mark.parametrize(
    "always_update_user_data, expected_is_equal", [(True, True), (False, False)]
)
def test_update_existing_user_record(
    always_update_user_data,
    google_response,
    google_response_update,
    callback_request,
    expected_is_equal,
    settings,
):
    # Arrange
    settings.GOOGLE_SSO_ALWAYS_UPDATE_USER_DATA = always_update_user_data
    importlib.reload(conf)
    helper = UserHelper(google_response, callback_request)
    helper.get_or_create_user()

    # Act
    helper = UserHelper(google_response_update, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert (user.first_name == google_response_update["given_name"]) == expected_is_equal
    assert (user.last_name == google_response_update["family_name"]) == expected_is_equal
    assert user.username == google_response_update["email"]
    assert user.email == google_response_update["email"]


def test_add_all_users_to_staff_list(faker, google_response, callback_request, settings):
    # Arrange
    settings.GOOGLE_SSO_STAFF_LIST = ["*"]
    settings.GOOGLE_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    importlib.reload(conf)

    emails = [
        faker.email(),
        faker.email(),
        faker.email(),
    ]

    # Act
    for email in emails:
        response = deepcopy(google_response)
        response["email"] = email
        helper = UserHelper(response, callback_request)
        helper.get_or_create_user()
        helper.find_user()

    # Assert
    assert User.objects.filter(is_staff=True).count() == 3


def test_create_staff_from_list(google_response, callback_request, settings):
    # Arrange
    settings.GOOGLE_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    settings.GOOGLE_SSO_STAFF_LIST = [google_response["email"]]
    importlib.reload(conf)

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.is_active is True
    assert user.is_staff is True
    assert user.is_superuser is False


def test_create_super_user_from_list(google_response, callback_request, settings):
    # Arrange
    settings.GOOGLE_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    settings.GOOGLE_SSO_SUPERUSER_LIST = [google_response["email"]]
    importlib.reload(conf)

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.is_active is True
    assert user.is_staff is True
    assert user.is_superuser is True


def test_different_null_values(google_response, callback_request, monkeypatch):
    # Arrange
    monkeypatch.setattr(conf, "GOOGLE_SSO_DEFAULT_LOCALE", "pt_BR")
    google_response_no_key = deepcopy(google_response)
    del google_response_no_key["locale"]
    google_response_key_none = deepcopy(google_response)
    google_response_key_none["locale"] = None

    # Act
    no_key_helper = UserHelper(google_response_no_key, callback_request)
    no_key_helper.get_or_create_user()
    user_one = no_key_helper.find_user()

    none_key_helper = UserHelper(google_response_key_none, callback_request)
    none_key_helper.get_or_create_user()
    user_two = none_key_helper.find_user()

    # Assert
    assert user_one.googlessouser.locale == "pt_BR"
    assert user_two.googlessouser.locale == "pt_BR"


def test_get_or_create_user_with_full_args(google_response, callback_request, settings):
    # Arrange
    settings.GOOGLE_SSO_PRE_CREATE_USER_RETURN_FULL_ARGS = True
    importlib.reload(conf)
    extra_args = {
        "defaults": {
            "username": "custom_username",
            "email": google_response["email"],
        },
        "email__iexact": google_response["email"],
    }

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user(extra_args)

    # Assert
    assert user.username == "custom_username"
    assert user.email == google_response["email"]


def test_get_or_create_user_with_full_args_custom_lookup(
    google_response, callback_request, settings
):
    # Arrange
    settings.GOOGLE_SSO_PRE_CREATE_USER_RETURN_FULL_ARGS = True
    importlib.reload(conf)
    extra_args = {
        "defaults": {
            "username": "custom_username",
            "email": google_response["email"],
        },
        "id__exact": google_response["id"],
    }

    # Act
    helper = UserHelper(google_response, callback_request)
    user = helper.get_or_create_user(extra_args)

    # Assert
    assert user.username == "custom_username"
    assert user.email == google_response["email"]


def test_duplicated_emails(google_response, callback_request):
    # Arrange
    User.objects.create(
        email=google_response["email"].upper(),
        username=google_response["email"].upper(),
        first_name=google_response["given_name"],
        last_name=google_response["family_name"],
    )

    lowercase_email_response = deepcopy(google_response)
    lowercase_email_response["email"] = lowercase_email_response["email"].lower()
    uppercase_email_response = deepcopy(google_response)
    uppercase_email_response["email"] = uppercase_email_response["email"].upper()

    # Act
    user_one_helper = UserHelper(uppercase_email_response, callback_request)
    user_one_helper.get_or_create_user()
    user_one = user_one_helper.find_user()

    user_two_helper = UserHelper(lowercase_email_response, callback_request)
    user_two_helper.get_or_create_user()
    user_two = user_two_helper.find_user()

    # Assert
    assert user_one.id == user_two.id
    assert user_one.email == user_two.email
    assert User.objects.count() == 1
