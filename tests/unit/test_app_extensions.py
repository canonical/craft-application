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
"""Tests for the Witchcraft and Testcraft extensions."""

import pathlib

import pytest
from craft_application import services
from testcraft.extensions import TestcraftExtension
from witchcraft.extensions import PotionExtension


def test_witchcraft_extension(app_metadata, fake_services):
    services.ExtensionService.register("potion", PotionExtension)
    data = {
        "base": "ubuntu@24.04",
        "extensions": ["potion"],
        "parts": {},
        "components": {"vial": {"version": "1"}, "flask": {"summary": "mine"}},
    }

    services.ExtensionService(app_metadata, fake_services).apply_extensions(
        data, project_root=pathlib.Path(), platform="amd64"
    )

    assert data["title"] == "Potion Cauldron (mystic)"
    assert data["parts"]["potion/brewing"]["stage-packages"] == ["belladonna"]
    assert data["components"] == {
        "vial": {"version": "1", "summary": "A magical vial"},
        "flask": {"summary": "mine"},
    }


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_testcraft_extension_is_minimal(platform):
    extension = TestcraftExtension(
        project_root=pathlib.Path(),
        yaml_data={},
        app_name="testcraft",
        platform=platform,
    )
    data = {"parts": {}}

    extension.validate()
    extension.apply(data)

    assert data == {"parts": {}}
