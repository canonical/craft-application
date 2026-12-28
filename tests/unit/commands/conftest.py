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
"""Configuration for command unit tests."""

from __future__ import annotations

import pathlib
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import pytest
from craft_application import services
from craft_application.services.sourcestore import SourceStoreService
from craft_store.models import Plane
from craft_store.publisher import PublisherGateway

if TYPE_CHECKING:
    from craft_application.application import AppMetadata


@pytest.fixture
def fake_sourcestore_service_class():
    class FakeSourceStoreService(SourceStoreService):
        def __init__(
            self,
            app: AppMetadata,
            services: services.ServiceFactory,
        ) -> None:
            super().__init__(app, services, ephemeral_credential_storage=True)

        def _create_store_gateway(self) -> PublisherGateway:
            # Keep the same mock when login or logout create the client again.
            return getattr(self, "_craft_publisher_gateway", None) or Mock(
                spec=PublisherGateway
            )

    return FakeSourceStoreService


@pytest.fixture(autouse=True)
def _register_source_store(fake_sourcestore_service_class):
    services.ServiceFactory.register("source_store", fake_sourcestore_service_class)


@pytest.fixture
def source_store(
    fake_services: services.ServiceFactory, fake_sourcestore_service_class
) -> SourceStoreService:
    services.ServiceFactory.register("source_store", fake_sourcestore_service_class)
    return fake_services.get("source_store")


@pytest.fixture
def craft_publisher_gw_client_mock(source_store: SourceStoreService) -> Mock:
    return cast(Mock, source_store._craft_publisher_gateway)


@pytest.fixture(params=["craft/public", None], ids=["public_plane", "no_plane"])
def default_plane(request: pytest.FixtureRequest) -> Plane | None:
    if plane := request.param:
        plane = Plane.from_str(plane)
    return cast(Plane | None, plane)


@pytest.fixture
def sourcestore_data_dir() -> pathlib.Path:
    return (
        pathlib.Path(__file__).parent.parent.parent.parent
        / "tests"
        / "data"
        / "sourcestore"
    )
