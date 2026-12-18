# This file is part of craft-application.
#
# Copyright 2026 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU Lesser General Public License version 3, as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
# SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License along
# with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Integration tests for logging in and out of the Source Store on staging.

These go through ``SourceStoreService.login()`` and ``logout()``, then check the
login with the service's own store client. They need a staging Ubuntu One
account without two-factor auth, set in ``STAGING_SSO_USERNAME`` and
``STAGING_SSO_PASSWORD``.
"""

import base64
import os
import warnings
from collections.abc import Iterator

import keyring
import pytest
import pytest_mock
from craft_application import services
from craft_application.services.sourcestore._environment import ENV_VARS
from craft_application.services.sourcestore.source_store_service import (
    SourceStoreService,
)
from craft_store import errors

pytestmark = [pytest.mark.slow]

_SERVICE_MODULE = "craft_application.services.sourcestore.source_store_service"


@pytest.fixture
def staging_sso_credentials() -> tuple[str, str]:
    """Get the staging Ubuntu One credentials from the environment."""
    email = os.getenv("STAGING_SSO_USERNAME")
    password = os.getenv("STAGING_SSO_PASSWORD")
    if not email or not password:
        pytest.skip("STAGING_SSO_USERNAME and STAGING_SSO_PASSWORD are not set")
    return email, password


@pytest.fixture
def source_store(
    fake_services: services.ServiceFactory,
) -> Iterator[SourceStoreService]:
    """A real SourceStoreService that keeps its credentials in memory."""
    # Ephemeral storage swaps the global keyring backend; put it back afterwards.
    current_keyring = keyring.get_keyring()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # "experimental" warning
        services.ServiceFactory.register("source_store", SourceStoreService)
        fake_services.update_kwargs("source_store", ephemeral_credential_storage=True)
        service = fake_services.get("source_store")
    yield service
    keyring.set_keyring(current_keyring)


@pytest.fixture
def mock_prompts(mocker: pytest_mock.MockerFixture) -> pytest_mock.MockType:
    """Stop the login from prompting, and skip if the account needs an OTP."""
    mocker.patch(
        f"{_SERVICE_MODULE}.emit.prompt",
        side_effect=lambda *_, **__: pytest.skip("The staging account requires an OTP"),
    )
    return mocker.patch(f"{_SERVICE_MODULE}.prompt_login")


def _whoami(source_store: SourceStoreService) -> dict:
    """Call whoami with the service's own store client."""
    return source_store._craft_publisher_gateway.whoami()


def test_login_and_logout(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
) -> None:
    """The service's store client works after login and fails after logout."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = staging_sso_credentials

    source_store.login()

    # The first request exchanges the Ubuntu One macaroons; the second reuses
    # the saved store token.
    assert _whoami(source_store)["account"]["email"] == email
    assert _whoami(source_store)["account"]["email"] == email

    source_store.logout()

    source_store._credential_storage.ensure_no_credentials()
    with pytest.raises(errors.CredentialsUnavailable):
        _whoami(source_store)


def test_git_url_after_login(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
) -> None:
    """The git URL gets the store token, even before any other store request."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = staging_sso_credentials
    source_store.login()

    url = source_store._git_url_with_credentials("https://git.example.com/repo")

    token = source_store._credential_storage.get_credentials()
    assert url == f"https://{source_store.clone_user}:{token}@git.example.com/repo"
    assert _whoami(source_store)["account"]["email"] == email
    source_store.logout()


def test_login_again_in_same_process(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
) -> None:
    """A logout and new login in the same process use the new credentials."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = staging_sso_credentials
    source_store.login()
    _whoami(source_store)
    source_store.logout()

    source_store.login()

    assert _whoami(source_store)["account"]["email"] == email
    source_store.logout()


def _service_from_environment(
    source_store: SourceStoreService, monkeypatch: pytest.MonkeyPatch, credentials: str
) -> SourceStoreService:
    """Create a service that reads its credentials from the environment."""
    assert ENV_VARS.source_store_credentials
    monkeypatch.setenv(
        ENV_VARS.source_store_credentials,
        base64.b64encode(credentials.encode()).decode(),
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # "experimental" warning
        return SourceStoreService(source_store._app, source_store._services)


def test_ubuntu_one_credentials_from_environment(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ubuntu One credentials exported from a login work from the environment."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = staging_sso_credentials
    source_store.login()
    exported = source_store._credential_storage.get_credentials()

    env_source_store = _service_from_environment(source_store, monkeypatch, exported)

    assert _whoami(env_source_store)["account"]["email"] == email
    source_store.logout()


def test_store_token_from_environment(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A store token from the Ubuntu One exchange works from the environment."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = staging_sso_credentials
    source_store.login()
    _whoami(source_store)  # Exchange the Ubuntu One macaroons for a store token.
    store_token = source_store._credential_storage.get_credentials()

    env_source_store = _service_from_environment(source_store, monkeypatch, store_token)

    assert _whoami(env_source_store)["account"]["email"] == email
    source_store.logout()


def test_login_when_logged_in(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
) -> None:
    """Logging in a second time fails without replacing the stored token."""
    mock_prompts.return_value = staging_sso_credentials
    source_store.login()
    stored = source_store._credential_storage.get_credentials()

    with pytest.raises(errors.CredentialsAlreadyAvailable):
        source_store.login()

    assert source_store._credential_storage.get_credentials() == stored
    source_store.logout()


def test_login_wrong_password(
    source_store: SourceStoreService,
    staging_sso_credentials: tuple[str, str],
    mock_prompts: pytest_mock.MockType,
) -> None:
    """A wrong password raises a store error and stores nothing."""
    email, _ = staging_sso_credentials
    mock_prompts.return_value = (email, "not-the-password")

    with pytest.raises(errors.CraftStoreError):
        source_store.login()

    source_store._credential_storage.ensure_no_credentials()


@pytest.mark.usefixtures("staging_sso_credentials")
def test_logout_when_logged_out(source_store: SourceStoreService) -> None:
    """Logging out without credentials succeeds."""
    source_store.logout()

    source_store._credential_storage.ensure_no_credentials()
