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
from craft_application.services.sourcestore._environment import ENV_VARS
from craft_application.services.sourcestore.auth import SourceStoreAuth
from craft_store import creds
from craft_store.auth import Auth
from craft_store.errors import CredentialsUnavailable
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
def credential_storage() -> Auth:
    return Auth(application_name="testcraft-dev-token", host="x", ephemeral=True)


@pytest.fixture
def store_auth(credential_storage: Auth) -> SourceStoreAuth:
    return SourceStoreAuth(
        auth=credential_storage,
        api_base_url="https://api.example.com",
        client_description="testcraft@host",
    )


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


def _request_header(store_auth: SourceStoreAuth) -> str:
    flow = store_auth.auth_flow(httpx.Request("GET", "https://api.example.com/x"))
    return next(flow).headers["Authorization"]


def test_store_auth_developer_token(
    credential_storage: Auth, store_auth: SourceStoreAuth
) -> None:
    """A stored developer token is used as-is, without an exchange."""
    credential_storage.set_credentials(
        creds.DeveloperToken(macaroon="dev-token").model_dump_json()
    )

    assert store_auth.get_token_from_keyring() == "dev-token"
    assert _request_header(store_auth) == "Macaroon dev-token"


def test_store_auth_exchanges_ubuntu_one_macaroons(
    mocker: pytest_mock.MockerFixture,
    credential_storage: Auth,
    store_auth: SourceStoreAuth,
    ubuntu_one_macaroons: str,
) -> None:
    """Ubuntu One macaroons are exchanged once and the store token is saved."""
    credential_storage.set_credentials(ubuntu_one_macaroons)
    exchange_url = "https://api.example.com/v1/tokens/usso/exchange"
    mock_post = mocker.patch(
        "craft_store._httpx_auth.httpx.post",
        return_value=httpx.Response(
            200,
            json={"macaroon": "store-token"},
            request=httpx.Request("POST", exchange_url),
        ),
    )

    assert _request_header(store_auth) == "Macaroon store-token"
    assert _request_header(store_auth) == "Macaroon store-token"
    assert store_auth.get_token_from_keyring() == "store-token"
    assert credential_storage.get_credentials() == "store-token"
    mock_post.assert_called_once()
    assert mock_post.call_args.args == (exchange_url,)
    assert mock_post.call_args.kwargs["json"] == {
        "client-description": "testcraft@host"
    }


def test_store_auth_reads_credentials_per_request(
    credential_storage: Auth, store_auth: SourceStoreAuth
) -> None:
    """A logout and new login in the same process take effect at once."""
    credential_storage.set_credentials("old-token")
    assert _request_header(store_auth) == "Macaroon old-token"

    credential_storage.set_credentials("new-token", force=True)
    assert _request_header(store_auth) == "Macaroon new-token"

    credential_storage.del_credentials()
    with pytest.raises(CredentialsUnavailable):
        _request_header(store_auth)
