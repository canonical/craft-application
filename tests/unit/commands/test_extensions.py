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
# SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License along
# with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Tests for the extension commands."""

import argparse

import pytest
from craft_application import errors, services, util
from craft_application.commands import get_extensions_command_group
from craft_application.commands.extensions import (
    ExpandExtensionsCommand,
    ExtensionsCommand,
    ListExtensionsCommand,
)
from craft_application.extensions import Extension


class _FakeExtension(Extension):
    extension_name = "fake"

    @staticmethod
    def get_supported_bases():
        return ("ubuntu@24.04", "ubuntu@22.04")

    @staticmethod
    def is_experimental(base):
        return base == "ubuntu@24.04"

    def get_root_snippet(self):
        return {"title": f"Expanded for {self.platform}"}

    def get_parts_snippet(self):
        return {self.get_part_name("part"): {"plugin": "nil"}}


class _OtherExtension(_FakeExtension):
    extension_name = "another"

    @staticmethod
    def get_supported_bases():
        return ("ubuntu@22.04",)

    @staticmethod
    def is_experimental(base):
        return False


def _register(extension_class):
    services.ExtensionService.register(
        extension_class.extension_name,
        extension_class.__name__,
        module=extension_class.__module__,
    )


@pytest.fixture
def raw_project(fake_services, mocker):
    """Make the project service's raw project one that declares extensions."""
    project = {
        "name": "my-project",
        "base": "ubuntu@22.04",
        "platforms": {"my-platform": {"build-on": ["amd64"], "build-for": ["amd64"]}},
        "extensions": ["fake"],
        "parts": {"my-part": {"plugin": "nil"}},
    }
    project_service = fake_services.get("project")
    mocker.patch.object(project_service, "get_raw", side_effect=lambda: project)
    mocker.patch.object(
        project_service,
        "get_platforms",
        return_value={"my-platform": {"build-on": ["amd64"], "build-for": ["amd64"]}},
    )
    return project


def _command(command_class, app_metadata, fake_services):
    return command_class({"app": app_metadata, "services": fake_services})


def test_get_extensions_command_group():
    group = get_extensions_command_group()

    assert group.name == "Extensions"
    assert group.commands == [
        ListExtensionsCommand,
        ExtensionsCommand,
        ExpandExtensionsCommand,
    ]


def test_extensions_is_hidden_alias():
    assert issubclass(ExtensionsCommand, ListExtensionsCommand)
    assert ExtensionsCommand.hidden
    assert not ExtensionsCommand.common


@pytest.mark.parametrize("command_class", [ListExtensionsCommand, ExtensionsCommand])
def test_list_extensions(command_class, app_metadata, fake_services, emitter):
    _register(_FakeExtension)
    _register(_OtherExtension)
    command = _command(command_class, app_metadata, fake_services)

    command.run(argparse.Namespace())

    emitter.assert_message(
        "Extension name    Supported bases             Experimental bases\n"
        "----------------  --------------------------  --------------------\n"
        "another           ubuntu@22.04\n"
        "fake              ubuntu@22.04, ubuntu@24.04  ubuntu@24.04"
    )


def test_list_extensions_none(app_metadata, fake_services, emitter):
    command = _command(ListExtensionsCommand, app_metadata, fake_services)

    command.run(argparse.Namespace())

    emitter.assert_message("No extensions are available.")


def test_expand_extensions_fill_parser(app_metadata, fake_services):
    command = _command(ExpandExtensionsCommand, app_metadata, fake_services)
    parser = argparse.ArgumentParser()

    command.fill_parser(parser)

    assert parser.parse_args([]).platform is None
    assert parser.parse_args(["--platform", "x"]).platform == "x"


def test_expand_extensions_doesnt_load_project(app_metadata, fake_services):
    """The raw project is used, so the app doesn't need to render the project."""
    command = _command(ExpandExtensionsCommand, app_metadata, fake_services)

    assert not command.needs_project(argparse.Namespace(platform=None))


@pytest.mark.parametrize("platform", [None, "my-platform"])
def test_expand_extensions(app_metadata, fake_services, raw_project, emitter, platform):
    _register(_FakeExtension)
    command = _command(ExpandExtensionsCommand, app_metadata, fake_services)

    command.run(argparse.Namespace(platform=platform))

    expected = {
        "name": "my-project",
        "base": "ubuntu@22.04",
        "platforms": raw_project["platforms"],
        "parts": {"my-part": {"plugin": "nil"}, "fake.part": {"plugin": "nil"}},
        "title": f"Expanded for {platform}",
    }
    emitter.assert_message(util.dump_yaml(expected).rstrip())


def test_expand_extensions_invalid_platform(app_metadata, fake_services, raw_project):
    _register(_FakeExtension)
    command = _command(ExpandExtensionsCommand, app_metadata, fake_services)

    with pytest.raises(errors.InvalidPlatformError, match="'nope' not found"):
        command.run(argparse.Namespace(platform="nope"))


def test_expand_extensions_error(app_metadata, fake_services, raw_project):
    """Errors from the extension service are passed on."""
    raw_project["extensions"] = ["missing"]
    command = _command(ExpandExtensionsCommand, app_metadata, fake_services)

    with pytest.raises(errors.ExtensionError, match="'missing' does not exist"):
        command.run(argparse.Namespace(platform=None))
