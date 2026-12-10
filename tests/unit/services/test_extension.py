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
"""Tests for the extension service."""

import pathlib

import pytest
from craft_application import errors, services
from testcraft.extensions import TestcraftExtension


class _Experimental(TestcraftExtension):
    name = "experimental"

    @staticmethod
    def is_experimental(base):
        return True


@pytest.fixture
def extension_service(app_metadata, fake_services) -> services.ExtensionService:
    services.ExtensionService.register("testcraft-extension", TestcraftExtension)
    return services.ExtensionService(app_metadata, fake_services)


def test_register_by_name_requires_module():
    with pytest.raises(KeyError):
        services.ExtensionService.register("x", "TestcraftExtension")


def test_register_by_class_forbids_module():
    with pytest.raises(KeyError):
        services.ExtensionService.register("x", TestcraftExtension, module="m")


def test_lazy_registration(extension_service):
    services.ExtensionService.register(
        "lazy", "TestcraftExtension", module="testcraft.extensions"
    )

    assert extension_service.get_extension_class("lazy") is TestcraftExtension


def test_unknown_extension(extension_service):
    with pytest.raises(errors.ExtensionError, match="'nope' does not exist"):
        extension_service.get_extension_class("nope")


def test_list_extensions(extension_service):
    services.ExtensionService.register("experimental", _Experimental)

    assert extension_service.list_extensions() == [
        services.extension.ExtensionInfo("experimental", [], experimental=True),
        services.extension.ExtensionInfo("testcraft-extension", [], experimental=False),
    ]


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_apply_extensions(extension_service, platform):
    data = {"extensions": ["testcraft-extension"], "parts": {}}

    extension_service.apply_extensions(
        data, project_root=pathlib.Path(), platform=platform
    )

    assert data == {"extensions": ["testcraft-extension"], "parts": {}}


def test_apply_no_extensions(extension_service):
    data = {"name": "x"}

    extension_service.apply_extensions(data, project_root=pathlib.Path(), platform=None)

    assert data == {
        "name": "x",
    }


@pytest.mark.parametrize("declared", ["foo", [1], {"a": "b"}])
def test_apply_invalid_declaration(extension_service, declared):
    with pytest.raises(errors.ExtensionError, match="must be a list"):
        extension_service.apply_extensions(
            {"extensions": declared}, project_root=pathlib.Path(), platform=None
        )


def test_experimental_disabled(extension_service, mocker):
    services.ExtensionService.register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=False)

    with pytest.raises(errors.ExtensionError, match="is experimental") as exc:
        extension_service.apply_extensions(
            {"extensions": ["experimental"], "base": "ubuntu@24.04"},
            project_root=pathlib.Path(),
            platform=None,
        )

    assert "TESTCRAFT_ENABLE_EXPERIMENTAL_EXTENSIONS" in exc.value.resolution


def test_experimental_enabled(extension_service, mocker, emitter):
    services.ExtensionService.register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=True)

    extension_service.apply_extensions(
        {"extensions": ["experimental"], "base": "ubuntu@24.04"},
        project_root=pathlib.Path(),
        platform=None,
    )

    emitter.assert_progress("*EXPERIMENTAL* extension 'experimental' enabled")
