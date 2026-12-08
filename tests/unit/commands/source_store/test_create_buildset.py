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
from unittest.mock import Mock

import pytest
from craft_application import application, errors, models, services
from craft_application.commands import source_store
from craft_cli.pytest_plugin import RecordingEmitter
from craft_store.models import Plane
from craft_store.publisher import StoreEntityReference


def get_create_buildset_command_args(
    *,
    channel: str = "test/edge",
    plane: Plane | None = None,
) -> argparse.Namespace:
    return argparse.Namespace(channel=channel, plane=plane)


@pytest.fixture
def create_buildset_command(
    app_metadata: application.AppMetadata,
    fake_services: services.ServiceFactory,
    fake_project: models.Project,
) -> source_store.CreateBuildsetCommand:
    fake_services.get("project").set(fake_project)  # ty: ignore[missing-attribute]
    return source_store.CreateBuildsetCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


def test_create_buildset_no_buildsets_created(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
) -> None:
    args = get_create_buildset_command_args()
    craft_publisher_gw_client_mock.create_buildset.return_value = []
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_message("No buildsets were created")


def test_create_buildset_single_buildset(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    default_plane: Plane | None,
    emitter: RecordingEmitter,
) -> None:
    test_buildset = "test-buildset"
    args = get_create_buildset_command_args(plane=default_plane)
    craft_publisher_gw_client_mock.create_buildset.return_value = [
        StoreEntityReference(id=test_buildset),
    ]
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_message(
        f"Run '{create_buildset_command._app.name} buildsets "
        f"--buildset-id {source_store._shorten_str(test_buildset)} --channel "
        f"{args.channel}' to track the binary releases"
    )


def test_create_buildset_multiple_buildsets(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
) -> None:
    test_buildsets = ["1buildset", "2buildset", "3buildset"]
    args = get_create_buildset_command_args()
    craft_publisher_gw_client_mock.create_buildset.return_value = [
        StoreEntityReference(id=test_buildset) for test_buildset in test_buildsets
    ]
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_debug(f"Created {len(test_buildsets)} buildsets")
    emitter.assert_progress(
        "Run following commands to track the binary releases:\n",
        permanent=True,
    )
    emitter.assert_message(
        "\n".join(
            f"  {create_buildset_command._app.name} buildsets"
            f" --buildset-id {source_store._shorten_str(test_buildset)}"
            f" --channel {args.channel}"
            for test_buildset in test_buildsets
        )
    )


def get_args(*, channel: str = "craft/edge", plane: str | None) -> list[str]:
    args = ["--channel", channel]
    if plane:
        args.extend(["--plane", plane])
    return args


@pytest.mark.parametrize(
    "plane",
    ["craft/public", "craft/security", "a/b", "ubuntu/test"],
)
def test_parsing_plane_arg(
    create_buildset_command: source_store.CreateBuildsetCommand,
    plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    create_buildset_command.fill_parser(parser)

    parsed = parser.parse_args(get_args(plane=plane))
    assert isinstance(parsed.plane, source_store.Plane)


@pytest.mark.parametrize(
    "incorrect_plane",
    ["craft", "  ", "ubuntu", "a/b/c"],
)
def test_rejecting_incorrect_plane_arg(
    create_buildset_command: source_store.CreateBuildsetCommand,
    incorrect_plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    create_buildset_command.fill_parser(parser)

    with pytest.raises(
        errors.IncorrectPlaneSpecifiedError,
        match=f"Incorrect plane {incorrect_plane!r} specified",
    ):
        _ = parser.parse_args(get_args(plane=incorrect_plane))
