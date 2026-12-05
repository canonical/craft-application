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
"""Tests for extension commands."""

import argparse

import pytest
from craft_application import services
from craft_application.commands import (
    ExpandExtensionsCommand,
    ListExtensionsCommand,
    get_extensions_command_group,
)
from testcraft.extensions import TestcraftExtension
from witchcraft.extensions import PotionExtension


def test_command_group():
    group = get_extensions_command_group()

    assert set(group.commands) == {ListExtensionsCommand, ExpandExtensionsCommand}


def test_list_extensions(app_metadata, fake_services, emitter):
    services.ExtensionService.register("potion", PotionExtension)
    services.ExtensionService.register("testcraft-extension", TestcraftExtension)
    command = ListExtensionsCommand({"app": app_metadata, "services": fake_services})

    command.run(argparse.Namespace())

    emitter.assert_message(
        "Extension            Supported bases             Experimental\n"
        "potion               ubuntu@22.04, ubuntu@24.04  no\n"
        "testcraft-extension  all                         no"
    )


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_expand_extensions(app_metadata, fake_services, mocker, emitter, platform):
    services.ExtensionService.register("potion", PotionExtension)
    mocker.patch.object(
        fake_services.get("project"),
        "get_raw",
        return_value={
            "name": "x",
            "base": "ubuntu@24.04",
            "extensions": ["potion"],
            "parts": {"p": {"plugin": "nil"}},
        },
    )
    command = ExpandExtensionsCommand({"app": app_metadata, "services": fake_services})

    command.run(argparse.Namespace(platform=platform))

    output = emitter.interactions[-1].args[1]
    assert "title: Potion Cauldron (mystic)" in output
    assert "potion/brewing:" in output
