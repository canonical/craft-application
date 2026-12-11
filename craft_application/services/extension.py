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
from typing import TYPE_CHECKING, Any, ClassVar, cast

from craft_cli import emit

from craft_application import errors
from craft_application.services import base

if TYPE_CHECKING:
    from pathlib import Path

    from craft_application.extensions import Extension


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
        """Remove an extension from the registry.

        :raises KeyError: If no extension has this name.
        """
        del cls._extension_classes[name]

    @classmethod
    def reset(cls) -> None:
        """Remove all registered extensions."""
        cls._extension_classes.clear()

    @classmethod
    def get_extension_names(cls) -> list[str]:
        """Get the names of all registered extensions, sorted."""
        return sorted(cls._extension_classes)

    @classmethod
    def get_extension_class(cls, name: str) -> type[Extension]:
        """Get an extension class by name, importing it if necessary.

        :raises ExtensionError: If no extension has this name.
        """
        if name not in cls._extension_classes:
            available = ", ".join(repr(n) for n in cls.get_extension_names())
            raise errors.ExtensionError(
                f"Extension {name!r} does not exist.",
                resolution=f"Available extensions: {available}."
                if available
                else "No extensions are available for this application.",
            )
        entry = cls._extension_classes[name]
        if isinstance(entry, tuple):
            module_name, class_name = entry
            module = importlib.import_module(module_name)
            return cast("type[Extension]", getattr(module, class_name))
        return entry

    def apply_extensions(
        self,
        yaml_data: dict[str, Any],
        *,
        project_root: Path,
        platform: str | None,
    ) -> None:
        """Apply the extensions declared in a project to its raw data, in place.

        Extensions are applied in alphabetical order so the result doesn't depend
        on the order they're declared in. Each extension is applied once and sees
        the project as modified by the extensions before it. Declarations are
        collected and removed by :meth:`_get_declared_extensions`.

        This should be called on the raw project before it is rendered as a model.

        :param yaml_data: The raw project data.
        :param project_root: The directory containing the project file.
        :param platform: The name of the platform being processed, or None if
            there isn't one.
        :raises ExtensionError: If an extension is unknown, invalid for the project,
            or experimental and not enabled.
        """
        declared = self._get_declared_extensions(yaml_data)

        for name in sorted(declared):
            extension = self.get_extension_class(name)(
                project_root=project_root,
                yaml_data=copy.deepcopy(yaml_data),
                extension_name=name,
                app_name=self._app.name,
                platform=platform,
                targets=declared[name],
            )
            extension.validate()
            self._check_experimental(extension)
            emit.debug(f"Applying extension {name!r}")
            extension.apply(yaml_data)

    def _get_declared_extensions(
        self, yaml_data: dict[str, Any]
    ) -> dict[str, list[str]]:
        """Collect the extensions declared in a project and remove the declarations.

        By default, extensions are declared in the project's top-level
        ``extensions`` key and apply to the whole project, so their targets are
        empty.

        Applications that declare extensions elsewhere override this. For example,
        Snapcraft declares them in ``apps.<app>.extensions`` and returns the names
        of the apps that declared each extension as its targets, so an extension
        can merge its app snippet into only those apps.

        :param yaml_data: The raw project data, modified in place.
        :returns: A mapping of each declared extension's name to its targets.
        :raises ExtensionError: If the declarations are invalid.
        """
        # Only a missing or null key means "no extensions"; other falsey values
        # such as "" or {} are invalid and must not be silently accepted.
        declared = yaml_data.pop("extensions", None)
        if declared is None:
            return {}
        if not isinstance(declared, list) or not all(
            isinstance(name, str) for name in declared
        ):
            raise errors.ExtensionError(
                "The 'extensions' key must be a list of extension names.",
                resolution="Ensure all entries in 'extensions' are strings.",
            )
        return {name: [] for name in declared}

    def _check_experimental(self, extension: Extension) -> None:
        """Ensure experimental extensions are only used when enabled.

        :raises ExtensionError: If the extension is experimental and not enabled.
        """
        base_name = extension.yaml_data.get("base")
        if not extension.is_experimental(base_name):
            return
        if not self._services.get("config").get("enable_experimental_extensions"):
            raise errors.ExtensionError(
                f"Extension {extension.extension_name!r} is experimental.",
                resolution=(
                    f"Set {self._app.name.upper()}_ENABLE_EXPERIMENTAL_EXTENSIONS=1 "
                    "to enable experimental extensions."
                ),
            )
        emit.progress(
            f"*EXPERIMENTAL* extension {extension.extension_name!r} enabled",
            permanent=True,
        )
