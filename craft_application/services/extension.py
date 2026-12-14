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
    from collections.abc import Sequence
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

        :param name: The name of the extension, as used in a project file. This
            must match the class's ``extension_name``. It's needed here so lazily
            registered extensions can be listed without importing them.
        :param extension_class: Either an extension class or the name of one.
        :param module: If ``extension_class`` is a string, the module to import
            the class from when it is first needed.
        :raises ValueError: If ``module`` is missing for a class given by name, or
            set for a class given by value.
        """
        if isinstance(extension_class, str):
            if module is None:
                raise ValueError("Must set module if extension_class is set by name.")
            cls._extension_classes[name] = (module, extension_class)
        else:
            if module is not None:
                raise ValueError(
                    "Must not set module if extension_class is passed by value."
                )
            cls._extension_classes[name] = extension_class

    @classmethod
    def unregister(cls, name: str) -> None:
        """Remove an extension from the registry.

        :param name: The name of the extension.
        :raises KeyError: If no extension has this name.
        """
        del cls._extension_classes[name]

    @classmethod
    def reset(cls) -> None:
        """Remove all registered extensions."""
        cls._extension_classes.clear()

    @classmethod
    def get_extension_names(cls) -> list[str]:
        """Get the names of all registered extensions.

        :returns: The extension names, sorted.
        """
        return sorted(cls._extension_classes)

    @classmethod
    def get_extension_class(cls, name: str) -> type[Extension]:
        """Get an extension class by name, importing it if necessary.

        :param name: The name of the extension.
        :returns: The extension class.
        :raises ExtensionError: If no extension has this name.
        :raises ValueError: If the class's ``extension_name`` doesn't match the
            name it was registered with.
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
            entry = cast("type[Extension]", getattr(module, class_name))
        # The class's name is used for its part names, so a mismatch is a bug in
        # the application rather than in the project.
        extension_name = getattr(entry, "extension_name", None)
        if extension_name != name:
            raise ValueError(
                f"Extension class {entry.__name__} has extension_name "
                f"{extension_name!r} but is registered as {name!r}."
            )
        return entry

    def get_declared_extensions(self, yaml_data: dict[str, Any]) -> list[str]:
        """Get the extensions declared in a project, in the order to apply them.

        By default, extensions are declared in the project's top-level
        ``extensions`` key, which this removes from the project. The names are
        returned in the order they're declared in.

        Applications that declare extensions elsewhere override this to flatten
        their declarations into one ordered list. For example, Snapcraft declares
        extensions in ``apps.<app>.extensions``, so its override returns the names
        from every app, in the order they first appear. It can leave the
        declarations in place so its extensions can check which apps declared
        them.

        :param yaml_data: The raw project data.
        :returns: The names of the declared extensions, in the order to apply them.
            Duplicates are allowed and each extension is applied once.
        :raises ExtensionError: If the declarations are invalid.
        """
        # Only a missing or null key means "no extensions"; other falsey values
        # such as "" or {} are invalid and must not be silently accepted.
        declared = yaml_data.pop("extensions", None)
        if declared is None:
            return []
        if not isinstance(declared, list) or not all(
            isinstance(name, str) for name in declared
        ):
            raise errors.ExtensionError(
                "The 'extensions' key must be a list of extension names.",
                resolution="Ensure all entries in 'extensions' are strings.",
            )
        return declared

    def apply_extensions(
        self,
        yaml_data: dict[str, Any],
        extensions: Sequence[str],
        *,
        project_root: Path,
        platform: str | None,
    ) -> None:
        """Apply extensions to a project's raw data, in place.

        Extensions are applied in the order given, which is usually the list from
        :meth:`get_declared_extensions`. An extension listed more than once is
        applied once, at its first position. Each extension sees the project as
        modified by the extensions before it, and can change the whole project.

        This should be called on the raw project before it is rendered as a model.

        :param yaml_data: The raw project data.
        :param extensions: The names of the extensions to apply, in order.
        :param project_root: The directory containing the project file.
        :param platform: The name of the platform being processed, or None if
            there isn't one.
        :raises ExtensionError: If an extension is unknown, invalid for the project,
            or experimental and not enabled.
        """
        for name in dict.fromkeys(extensions):
            extension = self.get_extension_class(name)(
                project_root=project_root,
                yaml_data=copy.deepcopy(yaml_data),
                app_name=self._app.name,
                platform=platform,
            )
            extension.validate()
            self._check_experimental(extension)
            emit.debug(f"Applying extension {name!r}")
            extension.apply(yaml_data)

    def _check_experimental(self, extension: Extension) -> None:
        """Ensure experimental extensions are only used when enabled.

        :param extension: The extension to check.
        :raises ExtensionError: If the extension is experimental and not enabled.
        """
        base = extension.project_base
        # Like in Rockcraft, a project without a base has nothing to check.
        if base is None or not extension.is_experimental(base):
            return
        if not self._experimental_extensions_enabled():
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

    def _experimental_extensions_enabled(self) -> bool:
        """Check whether experimental extensions are enabled.

        :returns: The ``enable_experimental_extensions`` configuration option, or
            False if the application has no config service.
        """
        try:
            config = self._services.get("config")
        except AttributeError:  # The service factory raises this for unknown services.
            return False
        return bool(config.get("enable_experimental_extensions"))
