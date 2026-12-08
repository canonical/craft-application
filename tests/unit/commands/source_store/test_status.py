#  This file is part of craft-application.
#
#  Copyright 2025 Canonical Ltd.
#
#  This program is free software: you can redistribute it and/or modify it
#  under the terms of the GNU Lesser General Public License version 3, as
#  published by the Free Software Foundation.
#
#  This program is distributed in the hope that it will be useful, but WITHOUT
#  ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
#  SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
#  See the GNU Lesser General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

import argparse
import json
import pathlib
from typing import Any, cast
from unittest.mock import Mock

import pytest
from craft_application import application, models, services
from craft_application.commands import source_store
from craft_cli.pytest_plugin import RecordingEmitter
from craft_store.publisher import Releases, Revision


def get_status_command_args(
    *,
    package_name: str,
) -> argparse.Namespace:
    return argparse.Namespace(name=package_name)


@pytest.fixture
def fake_bin_releases(sourcestore_data_dir: pathlib.Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((sourcestore_data_dir / "status_bin_response.json").read_text()),
    )


@pytest.fixture
def fake_rock_releases(sourcestore_data_dir: pathlib.Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((sourcestore_data_dir / "status_rock_response.json").read_text()),
    )


@pytest.fixture
def fake_releases(fake_bin_releases: dict[str, Any]) -> Releases:
    return Releases.model_validate(fake_bin_releases)


@pytest.fixture
def status_command(
    app_metadata: application.AppMetadata,
    fake_services: services.ServiceFactory,
) -> source_store.StatusCommand:
    return source_store.StatusCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


def test_status_command(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_releases: Releases,
) -> None:
    args = get_status_command_args(package_name=fake_project.name)
    craft_publisher_gw_client_mock.list_releases.return_value = fake_releases
    assert status_command.run(args) is None, "Command executed with problems"


def test_generating_version_map(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_rock_releases: dict[str, Any],
) -> None:
    bin_releases = Releases.model_validate(fake_rock_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "rock-sha-full", "Commit was not discovered"
    version_map = status_command._create_version_map(releases=bin_releases)
    assert len(version_map) == 1
    _bin_release = version_map[("latest/edge", "amd64")]
    assert _bin_release.revision == "1"
    assert _bin_release.arch == "amd64"


def test_populating_channel_data_single_release(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_rock_releases: dict[str, Any],
) -> None:
    bin_releases = Releases.model_validate(fake_rock_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "rock-sha-full", "Commit was not discovered"
    version_map = status_command._populate_channel_data(releases=bin_releases)
    assert len(version_map) == 4

    assert version_map == [
        [
            "latest",  # Track
            "amd64",  # Arch
            "stable",  # Channel
            "-",  # Version
            "-",  # Revision
            "-",  # Commit
            "-",  # Progress
            "-",  # Expire at
        ],
        [
            "",
            "",
            "candidate",
            "-",
            "-",
            "-",
            "-",
            "-",
        ],
        [
            "",
            "",
            "beta",
            "-",
            "-",
            "-",
            "-",
            "-",
        ],
        [
            "",
            "",
            "edge",
            "-",
            "1",
            "rock-sh",
            "-",
            "-",
        ],
    ]


@pytest.fixture
def expected_bin_status_map(sourcestore_data_dir: pathlib.Path) -> str:
    return (sourcestore_data_dir / "status_bin_output.txt").read_text().rstrip()


def test_populating_channel_data_complex_releases(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
    fake_bin_releases: dict[str, Any],
    expected_bin_status_map: str,
) -> None:
    bin_releases = Releases.model_validate(fake_bin_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "commit3-full-sha", "Commit was not discovered"

    args = get_status_command_args(package_name=fake_project.name)
    craft_publisher_gw_client_mock.list_releases.return_value = bin_releases
    assert status_command.run(args) is None, "Command should finish without problems"

    emitter.assert_message(expected_bin_status_map)
