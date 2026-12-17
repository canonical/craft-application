#  This file is part of craft-application.
#
#  Copyright 2026 Canonical Ltd.
#
#  This program is free software: you can redistribute it and/or modify it
#  under the terms of the GNU Lesser General Public License version 3, as
#  published by the Free Software Foundation.
#
#  This program is distributed in the hope that it will be useful, but WITHOUT
#  ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
#  SATISFACTORY QUALITY, or A PARTICULAR PURPOSE.
#  See the GNU Lesser General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Unit tests for the authentication-related logic."""

import base64

import httpx
import pytest
import pytest_mock
from craft_application import services
from craft_application.errors import CraftError
from craft_application.services.sourcestore._environment import ENV_VARS
from craft_application.services.sourcestore.auth import get_publisher_gateway_url
from craft_application.services.sourcestore.source_store_service import (
    SourceStoreService,
)
from craft_application.util import get_hostname
from craft_store import UbuntuOneAuth, creds
from pymacaroons import Macaroon


def test_auth_from_env_var(monkeypatch, fake_services):
    """Test that SourceStoreService picks up auth from environment variable."""
    credentials = "test-credentials"
    encoded_credentials = base64.b64encode(credentials.encode()).decode()
    monkeypatch.setenv(ENV_VARS.source_store_credentials, encoded_credentials)

    source_store = fake_services.get("source_store")

    auth = source_store._credential_storage
    stored_credentials = auth.get_credentials()

    assert stored_credentials == credentials


@pytest.fixture
def ubuntu_one_macaroons() -> str:
    root = Macaroon(location="api.example.com", identifier="root", key="key")
    root.add_third_party_caveat("login.example.com", "caveat-key", "caveat-id")
    discharge = Macaroon(
        location="login.example.com", identifier="caveat-id", key="caveat-key"
    )
    return creds.marshal_u1_credentials(
        creds.UbuntuOneMacaroons(r=root.serialize(), d=discharge.serialize())
    )


def _set_env_credentials(monkeypatch: pytest.MonkeyPatch, credentials: str) -> None:
    assert ENV_VARS.source_store_credentials
    monkeypatch.setenv(
        ENV_VARS.source_store_credentials,
        base64.b64encode(credentials.encode()).decode(),
    )


def test_env_var_ubuntu_one_macaroons(
    monkeypatch: pytest.MonkeyPatch,
    fake_services: services.ServiceFactory,
    ubuntu_one_macaroons: str,
) -> None:
    """Ubuntu One macaroons in the environment are accepted."""
    _set_env_credentials(monkeypatch, ubuntu_one_macaroons)

    source_store = fake_services.get("source_store")

    assert source_store._credential_storage.get_credentials() == ubuntu_one_macaroons


def test_env_var_developer_token_rejected(
    monkeypatch: pytest.MonkeyPatch, fake_services: services.ServiceFactory
) -> None:
    """A developer token in the environment fails with a clear error."""
    _set_env_credentials(
        monkeypatch, creds.DeveloperToken(macaroon="dev-token").model_dump_json()
    )

    with pytest.raises(CraftError, match="no longer supported") as exc_info:
        fake_services.get("source_store")

    assert exc_info.value.resolution == (
        "Log in again and export the new credentials, or use a store token."
    )


def test_store_auth(source_store: SourceStoreService) -> None:
    """Store requests use craft-store's Ubuntu One auth."""
    store_auth = source_store._create_store_auth()

    assert isinstance(store_auth, UbuntuOneAuth)
    assert store_auth._auth is source_store._credential_storage
    assert store_auth._api_base_url == get_publisher_gateway_url()
    assert store_auth._client_description == f"testcraft@{get_hostname()}"


def test_git_url_exchanges_ubuntu_one_macaroons(
    mocker: pytest_mock.MockerFixture,
    source_store: SourceStoreService,
    ubuntu_one_macaroons: str,
) -> None:
    """The git URL gets a store token, exchanging the macaroons if needed."""
    source_store._credential_storage.set_credentials(ubuntu_one_macaroons)
    exchange_url = f"{get_publisher_gateway_url()}/v1/tokens/usso/exchange"
    mock_post = mocker.patch(
        "craft_store._httpx_auth.httpx.post",
        return_value=httpx.Response(
            200,
            json={"macaroon": "store-token"},
            request=httpx.Request("POST", exchange_url),
        ),
    )

    url = source_store._git_url_with_credentials("https://git.example.com/repo")

    assert url == f"https://{source_store.clone_user}:store-token@git.example.com/repo"
    assert source_store._credential_storage.get_credentials() == "store-token"
    mock_post.assert_called_once()
    assert mock_post.call_args.args == (exchange_url,)
    assert mock_post.call_args.kwargs["json"] == {
        "client-description": f"testcraft@{get_hostname()}"
    }


@pytest.mark.parametrize("action", ["login", "logout"])
def test_login_logout_recreate_store_client(
    mocker: pytest_mock.MockerFixture,
    source_store: SourceStoreService,
    action: str,
) -> None:
    """Login and logout drop a store token the old client kept in memory."""
    mocker.patch(
        "craft_application.services.sourcestore.source_store_service.prompt_login",
        return_value=("email", "password"),
    )
    mocker.patch(
        "craft_application.services.sourcestore.source_store_service.UbuntuOneLogin.login_with"
    )
    new_client = mocker.Mock()
    mocker.patch.object(source_store, "_create_store_gateway", return_value=new_client)

    getattr(source_store, action)()

    assert source_store._craft_publisher_gateway is new_client
