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

import importlib
import pathlib

import pytest
from craft_application import errors, services
from craft_application.extensions import Extension


class _MinimalExtension(Extension):
    extension_name = "testcraft-extension"

    @staticmethod
    def get_supported_bases():
        return ()

    @staticmethod
    def is_experimental(base):
        return False


class _Experimental(_MinimalExtension):
    extension_name = "experimental"

    @staticmethod
    def is_experimental(base):
        return True


class _Recorder(_MinimalExtension):
    """Records the order extensions are applied in."""

    def apply(self, yaml_data):
        yaml_data.setdefault("applied", []).append(self.extension_name)


class _RecorderA(_Recorder):
    extension_name = "a"


class _RecorderB(_Recorder):
    extension_name = "b"


def _register(name, extension_class):
    """Register an extension class from a module, as apps do."""
    services.ExtensionService.register(
        name, extension_class.__name__, module=extension_class.__module__
    )


def _apply(service, yaml_data, **kwargs):
    """Apply the declared extensions, as an app's project service does."""
    service.apply_extensions(
        yaml_data, service.get_declared_extensions(yaml_data), **kwargs
    )


@pytest.fixture
def extension_service(app_metadata, fake_services) -> services.ExtensionService:
    _register("testcraft-extension", _MinimalExtension)
    return services.ExtensionService(app_metadata, fake_services)


def test_service_factory(fake_services):
    assert isinstance(fake_services.get("extension"), services.ExtensionService)


def test_lazy_registration(extension_service):
    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    witchcraft_extensions = importlib.import_module("witchcraft.extensions")

    assert (
        extension_service.get_extension_class("potion")
        is witchcraft_extensions.PotionExtension
    )


def test_lazy_registration_imports_on_use(extension_service, mocker):
    """Registering an extension doesn't import it."""
    spy = mocker.spy(importlib, "import_module")

    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    spy.assert_not_called()

    extension_service.get_extension_class("potion")
    spy.assert_called_once_with("witchcraft.extensions")


def test_name_mismatch(extension_service):
    """The registered name must match the class's ``extension_name``."""
    services.ExtensionService.register(
        "other", "PotionExtension", module="witchcraft.extensions"
    )

    with pytest.raises(ValueError, match="registered as 'other'"):
        extension_service.get_extension_class("other")


def test_unregister(extension_service):
    services.ExtensionService.unregister("testcraft-extension")

    assert extension_service.get_extension_names() == []


def test_get_extension_names(extension_service):
    _register("a", _RecorderA)

    assert extension_service.get_extension_names() == ["a", "testcraft-extension"]


def test_unknown_extension(extension_service):
    with pytest.raises(errors.ExtensionError, match="'nope' does not exist") as exc:
        extension_service.get_extension_class("nope")

    assert exc.value.resolution == "Available extensions: 'testcraft-extension'."


def test_unknown_extension_none_registered(extension_service):
    services.ExtensionService.reset()

    with pytest.raises(errors.ExtensionError) as exc:
        extension_service.get_extension_class("nope")

    assert exc.value.resolution == "No extensions are available for this application."


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_apply_extensions(extension_service, platform):
    data = {"extensions": ["testcraft-extension"], "parts": {}}

    _apply(extension_service, data, project_root=pathlib.Path(), platform=platform)

    assert data == {"parts": {}}


@pytest.mark.parametrize(
    "data",
    [
        {"name": "x"},
        {"name": "x", "extensions": None},
        {"name": "x", "extensions": []},
    ],
)
def test_apply_no_extensions(extension_service, data):
    _apply(extension_service, data, project_root=pathlib.Path(), platform=None)

    assert data == {"name": "x"}


def test_apply_declaration_order(extension_service):
    """By default, extensions are applied in the order they're declared in."""
    _register("b", _RecorderB)
    _register("a", _RecorderA)
    data = {"extensions": ["b", "a"]}

    _apply(extension_service, data, project_root=pathlib.Path(), platform=None)

    assert data == {"applied": ["b", "a"]}


def test_get_declared_extensions(extension_service):
    """Getting the declarations leaves them in the project."""
    data = {"name": "x", "extensions": ["b", "a", "b"]}

    assert extension_service.get_declared_extensions(data) == ["b", "a", "b"]
    assert data == {"name": "x", "extensions": ["b", "a", "b"]}


@pytest.mark.parametrize("data", [{"name": "x"}, {"name": "x", "extensions": ["a"]}])
def test_discard_declared_extensions(extension_service, data):
    extension_service.discard_declared_extensions(data)

    assert data == {"name": "x"}


def test_apply_given_order(extension_service):
    """Extensions are applied in exactly the order the app passes in."""
    _register("b", _RecorderB)
    _register("a", _RecorderA)
    data = {"extensions": ["a"]}

    extension_service.apply_extensions(
        data, ["b", "a"], project_root=pathlib.Path(), platform=None
    )

    # The service doesn't read the project's declarations itself, but it
    # removes them once the extensions are applied.
    assert data == {"applied": ["b", "a"]}


def test_apply_duplicates_once(extension_service):
    _register("a", _RecorderA)
    _register("b", _RecorderB)
    data = {"extensions": ["b", "a", "b"]}

    _apply(extension_service, data, project_root=pathlib.Path(), platform=None)

    assert data == {"applied": ["b", "a"]}


def test_apply_passes_context(extension_service, mocker):
    spy = mocker.spy(_MinimalExtension, "__init__")
    data = {"name": "x", "extensions": ["testcraft-extension"]}

    _apply(
        extension_service,
        data,
        project_root=pathlib.Path("/root"),
        platform="my-platform",
    )

    spy.assert_called_once_with(
        mocker.ANY,
        project_root=pathlib.Path("/root"),
        yaml_data={"name": "x", "extensions": ["testcraft-extension"]},
        app_name="testcraft",
        platform="my-platform",
    )


class _AppSnippetExtension(_MinimalExtension):
    """An extension that checks which apps declared it, like Snapcraft's."""

    extension_name = "desktop"

    def apply(self, yaml_data):
        super().apply(yaml_data)
        for app in yaml_data["apps"].values():
            if self.extension_name in app.get("extensions", []):
                app["plugs"] = ["desktop"]


class _PerAppExtensionService(services.ExtensionService):
    """Declares extensions per app, like Snapcraft."""

    def get_declared_extensions(self, yaml_data):
        # Flatten every app's declarations into one ordered list.
        return [
            name
            for app in yaml_data.get("apps", {}).values()
            for name in app.get("extensions", [])
        ]

    def discard_declared_extensions(self, yaml_data):
        for app in yaml_data.get("apps", {}).values():
            app.pop("extensions", None)


def test_apply_overridden_declarations(app_metadata, fake_services):
    """An app can flatten per-app declarations; each extension is applied once."""
    _register("desktop", _AppSnippetExtension)
    data = {
        "apps": {
            "one": {"command": "one", "extensions": ["desktop"]},
            "two": {"command": "two"},
            "three": {"command": "three", "extensions": ["desktop"]},
        },
    }

    _apply(
        _PerAppExtensionService(app_metadata, fake_services),
        data,
        project_root=pathlib.Path(),
        platform=None,
    )

    # The extension saw which apps declared it, and the declarations were then
    # removed by the app's override.
    assert data == {
        "apps": {
            "one": {"command": "one", "plugs": ["desktop"]},
            "two": {"command": "two"},
            "three": {"command": "three", "plugs": ["desktop"]},
        },
        "parts": {},
    }


def test_apply_unknown_extension(extension_service):
    with pytest.raises(errors.ExtensionError, match="does not exist"):
        _apply(
            extension_service,
            {"extensions": ["nope"]},
            project_root=pathlib.Path(),
            platform=None,
        )


@pytest.mark.parametrize("declared", ["foo", [1], {"a": "b"}, "", 0, {}, False])
def test_apply_invalid_declaration(extension_service, declared):
    with pytest.raises(errors.ExtensionError, match="must be a list"):
        _apply(
            extension_service,
            {"extensions": declared},
            project_root=pathlib.Path(),
            platform=None,
        )


def test_experimental_disabled(extension_service, mocker):
    _register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=False)

    with pytest.raises(errors.ExtensionError, match="is experimental") as exc:
        _apply(
            extension_service,
            {"extensions": ["experimental"], "base": "ubuntu@24.04"},
            project_root=pathlib.Path(),
            platform=None,
        )

    assert exc.value.resolution is not None
    assert "TESTCRAFT_ENABLE_EXPERIMENTAL_EXTENSIONS" in exc.value.resolution


def test_experimental_without_config_service(extension_service, mocker):
    """An app without a config service can't enable experimental extensions."""
    _register("experimental", _Experimental)
    mocker.patch.object(
        extension_service._services, "get", side_effect=AttributeError("config")
    )

    with pytest.raises(errors.ExtensionError, match="is experimental"):
        _apply(
            extension_service,
            {"extensions": ["experimental"], "base": "ubuntu@24.04"},
            project_root=pathlib.Path(),
            platform=None,
        )


def test_experimental_uses_base_not_build_base(extension_service, mocker):
    """Like Rockcraft, ``is_experimental`` receives the project's ``base``."""
    spy = mocker.spy(_Experimental, "is_experimental")
    _register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=True)

    _apply(
        extension_service,
        {"extensions": ["experimental"], "base": "bare", "build-base": "ubuntu@24.04"},
        project_root=pathlib.Path(),
        platform=None,
    )

    spy.assert_called_with("bare")


@pytest.mark.parametrize(
    ("data", "platform"),
    [
        ({}, None),
        ({"platforms": {"amd64": None}}, "amd64"),
        ({"platforms": {"p": {"build-for": ["amd64"]}}}, "p"),
    ],
)
def test_experimental_skipped_without_base(extension_service, mocker, data, platform):
    """Like Rockcraft, experimental status isn't checked without a base."""
    spy = mocker.spy(_Experimental, "is_experimental")
    _register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=False)

    _apply(
        extension_service,
        {**data, "extensions": ["experimental"]},
        project_root=pathlib.Path(),
        platform=platform,
    )

    spy.assert_not_called()


def test_experimental_uses_platform_base(extension_service, mocker):
    """Without a ``base``, the base comes from the platform, as in Charmcraft."""
    spy = mocker.spy(_Experimental, "is_experimental")
    _register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=True)

    _apply(
        extension_service,
        {
            "extensions": ["experimental"],
            "platforms": {"jammy": {"build-for": ["ubuntu@22.04:amd64"]}},
        },
        project_root=pathlib.Path(),
        platform="jammy",
    )

    spy.assert_called_with("ubuntu@22.04")


def test_experimental_enabled(extension_service, mocker, emitter):
    _register("experimental", _Experimental)
    mocker.patch.object(services.ConfigService, "get", return_value=True)

    _apply(
        extension_service,
        {"extensions": ["experimental"], "base": "ubuntu@24.04"},
        project_root=pathlib.Path(),
        platform=None,
    )

    emitter.assert_progress(
        "*EXPERIMENTAL* extension 'experimental' enabled", permanent=True
    )


@pytest.mark.parametrize("base", ["ubuntu@24.04", "ubuntu@26.04"])
def test_witchcraft_extension(app_metadata, fake_services, base):
    """Witchcraft's extension uses every snippet, including its own component one."""
    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    data = {
        "base": base,
        "extensions": ["potion"],
        "parts": {"mine": {"plugin": "nil"}},
        "components": {"vial": {"version": "1"}, "flask": {"summary": "mine"}},
    }

    _apply(
        services.ExtensionService(app_metadata, fake_services),
        data,
        project_root=pathlib.Path(),
        platform="amd64",
    )

    assert "extensions" not in data
    assert data["title"] == "Potion Cauldron"
    assert data["parts"]["mine"]["after"] == ["potion.brewing"]
    assert data["parts"]["potion.brewing"]["plugin"] == "nil"
    assert data["components"] == {
        "vial": {"version": "1", "summary": "A magical vial"},
        "flask": {"summary": "mine"},
    }


def test_witchcraft_extension_user_part(app_metadata, fake_services):
    """A user part that replaces the extension's part doesn't depend on itself."""
    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    data = {
        "base": "ubuntu@24.04",
        "extensions": ["potion"],
        "parts": {"potion.brewing": {"plugin": "dump"}, "mine": {"plugin": "nil"}},
    }

    _apply(
        services.ExtensionService(app_metadata, fake_services),
        data,
        project_root=pathlib.Path(),
        platform=None,
    )

    assert data["parts"] == {
        "potion.brewing": {"plugin": "dump"},
        "mine": {"plugin": "nil", "after": ["potion.brewing"]},
    }


@pytest.mark.parametrize("components", [["vial"], "vial", 1])
def test_witchcraft_extension_invalid_components(
    app_metadata, fake_services, components
):
    """Invalid components are left for the project model to report."""
    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    data = {"base": "ubuntu@24.04", "extensions": ["potion"], "components": components}

    _apply(
        services.ExtensionService(app_metadata, fake_services),
        data,
        project_root=pathlib.Path(),
        platform=None,
    )

    assert data["components"] == components


def test_witchcraft_extension_shared_component_mapping(app_metadata, fake_services):
    """Components sharing one mapping through a YAML alias get their own summary."""
    services.ExtensionService.register(
        "potion", "PotionExtension", module="witchcraft.extensions"
    )
    shared = {"version": "1"}
    data = {
        "base": "ubuntu@24.04",
        "extensions": ["potion"],
        "components": {"vial": shared, "flask": shared},
    }

    _apply(
        services.ExtensionService(app_metadata, fake_services),
        data,
        project_root=pathlib.Path(),
        platform=None,
    )

    assert data["components"] == {
        "vial": {"version": "1", "summary": "A magical vial"},
        "flask": {"version": "1", "summary": "A magical flask"},
    }
    assert shared == {"version": "1"}
