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
"""Service for registering and applying project extensions."""

from __future__ import annotations

import copy
import importlib
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, cast

from craft_cli import emit

from craft_application import errors
from craft_application.services import base

if TYPE_CHECKING:
    from pathlib import Path

    from craft_application.extensions import Extension


class ExtensionInfo(NamedTuple):
    """Summary information about a registered extension."""

    name: str
    bases: list[str]
    experimental: bool


class ExtensionService(base.AppService):
    """Registers extensions and applies them to projects."""

    _extension_classes: ClassVar[dict[str, tuple[str, str] | type[Extension]]] = {}

    @classmethod
    def register(
        cls,
        name: str,
        extension_class: type[Extension] | str,
        *,
        module: str | None = None,
    ) -> None:
        """Register an extension.

        :param name: The name of the extension, as used in a project file.
        :param extension_class: Either an extension class or the name of one.
        :param module: If ``extension_class`` is a string, the module to import
            the class from when it is first needed.
        """
        if isinstance(extension_class, str):
            if module is None:
                raise KeyError("Must set module if extension_class is set by name.")
            cls._extension_classes[name] = (module, extension_class)
        else:
            if module is not None:
                raise KeyError(
                    "Must not set module if extension_class is passed by value."
                )
            cls._extension_classes[name] = extension_class

    @classmethod
    def unregister(cls, name: str) -> None:
        """Remove an extension from the registry."""
        del cls._extension_classes[name]

    @classmethod
    def reset(cls) -> None:
        """Remove all registered extensions."""
        cls._extension_classes.clear()

    @classmethod
    def get_extension_class(cls, name: str) -> type[Extension]:
        """Get an extension class by name, importing it if necessary.

        :raises ExtensionError: If no extension has this name.
        """
        if name not in cls._extension_classes:
            available = ", ".join(repr(n) for n in sorted(cls._extension_classes))
            raise errors.ExtensionError(
                f"Extension {name!r} does not exist.",
                resolution=f"Available extensions: {available}"
                if available
                else "No extensions are available for this application.",
            )
        entry = cls._extension_classes[name]
        if isinstance(entry, tuple):
            module_name, class_name = entry
            module = importlib.import_module(module_name)
            return cast("type[Extension]", getattr(module, class_name))
        return entry

    def list_extensions(self) -> list[ExtensionInfo]:
        """List all registered extensions, sorted by name."""
        return [
            ExtensionInfo(
                name=name,
                bases=sorted(extension_class.get_supported_bases()),
                experimental=extension_class.is_experimental(None),
            )
            for name in sorted(self._extension_classes)
            for extension_class in (self.get_extension_class(name),)
        ]

    def apply_extensions(
        self,
        yaml_data: dict[str, Any],
        *,
        project_root: Path,
        platform: str | None,
    ) -> None:
        """Apply the extensions declared in a project to its raw data, in place.

        Extensions are applied in the order they are declared in the project's
        ``extensions`` key. Each extension sees the project as modified by the
        extensions before it.

        This should be called on the raw project before any grammar is processed.

        :param yaml_data: The raw project data.
        :param project_root: The directory containing the project file.
        :param platform: The name of the platform being processed, or None if
            there isn't one.
        :raises ExtensionError: If an extension is unknown, invalid for the project,
            or experimental and not enabled.
        """
        declared = yaml_data.get("extensions") or []
        if not isinstance(declared, list) or not all(
            isinstance(name, str) for name in declared
        ):
            raise errors.ExtensionError(
                "The 'extensions' key must be a list of extension names.",
                resolution="Ensure all entries in 'extensions' are strings.",
            )

        for name in declared:
            extension = self.get_extension_class(name)(
                project_root=project_root,
                yaml_data=copy.deepcopy(yaml_data),
                app_name=self._app.name,
                platform=platform,
            )
            extension.validate()
            self._check_experimental(extension, yaml_data)
            emit.debug(f"Applying extension {name!r}")
            extension.apply(yaml_data)

    def _check_experimental(
        self, extension: Extension, yaml_data: dict[str, Any]
    ) -> None:
        base_name = yaml_data.get("build-base") or yaml_data.get("base")
        if not extension.is_experimental(base_name):
            return
        if not self._services.get("config").get("enable_experimental_extensions"):
            raise errors.ExtensionError(
                f"Extension {extension.name!r} is experimental on base {base_name!r}.",
                resolution=(
                    f"Set {self._app.name.upper()}_ENABLE_EXPERIMENTAL_EXTENSIONS=1 "
                    "to enable experimental extensions."
                ),
            )
        emit.progress(f"*EXPERIMENTAL* extension {extension.name!r} enabled")
