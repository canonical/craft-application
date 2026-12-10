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
"""Extension base class definition."""

from __future__ import annotations

import abc
import copy
from typing import TYPE_CHECKING, Any, ClassVar

from craft_application import errors

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def merge_snippet(existing: Any, snippet: Any) -> Any:  # noqa: ANN401
    """Merge an extension snippet value into an existing project value.

    Values already set in the project take precedence over the extension. Lists
    are concatenated with the extension's items first, and duplicate strings are
    removed. Dictionaries are merged recursively.

    :param existing: The value currently in the project, or None if unset.
    :param snippet: The value provided by the extension.
    :returns: The merged value. The snippet is never modified.
    """
    if existing is None:
        return copy.deepcopy(snippet)

    if isinstance(existing, list) and isinstance(snippet, list):
        merged = copy.deepcopy(snippet) + existing
        if all(isinstance(item, str) for item in merged):
            return list(dict.fromkeys(merged))
        return merged

    if isinstance(existing, dict) and isinstance(snippet, dict):
        for key, value in snippet.items():
            existing[key] = merge_snippet(existing.get(key), value)
        return existing

    return existing


class Extension(abc.ABC):
    """Base class from which all extensions inherit.

    Extensions can add snippets to the project root, modify existing parts and
    add new parts. Applications that need other kinds of snippets can subclass
    this class and override :meth:`apply`, using :func:`merge_snippet` to combine
    their snippets with the project.
    """

    name: ClassVar[str]
    """The name used to refer to this extension in a project's ``extensions`` key."""

    def __init__(
        self,
        *,
        project_root: Path,
        yaml_data: dict[str, Any],
        app_name: str,
        platform: str | None = None,
    ) -> None:
        """Create an extension.

        :param project_root: The directory containing the project file.
        :param yaml_data: A copy of the raw project, as it is before this extension.
        :param app_name: The name of the application.
        :param platform: The name of the platform being processed, or None if no
            platform was selected.
        """
        self.project_root = project_root
        self.yaml_data = yaml_data
        self.app_name = app_name
        self.platform = platform

    @staticmethod
    @abc.abstractmethod
    def get_supported_bases() -> Sequence[str]:
        """Return the bases this extension supports. An empty sequence means all."""

    @staticmethod
    @abc.abstractmethod
    def is_experimental(base: str | None) -> bool:
        """Return whether this extension is experimental for the given base."""

    def get_root_snippet(self) -> dict[str, Any]:
        """Return the snippet to merge into the root of the project."""
        return {}

    def get_part_snippet(
        self,
        *,
        part_name: str,  # noqa: ARG002 (for subclasses)
        plugin_name: str | None,  # noqa: ARG002 (for subclasses)
    ) -> dict[str, Any]:
        """Return the snippet to merge into an existing part."""
        return {}

    def get_parts_snippet(self) -> dict[str, Any]:
        """Return new parts to add to the project.

        Part names must start with ``<extension name>/``.
        """
        return {}

    def validate(self) -> None:
        """Validate that the extension is compatible with the project.

        :raises ExtensionError: If the base is unsupported or part names are invalid.
        """
        base = self.yaml_data.get("build-base") or self.yaml_data.get("base")
        supported_bases = self.get_supported_bases()
        if base and supported_bases and base not in supported_bases:
            raise errors.ExtensionError(
                f"Extension {self.name!r} does not support base {base!r}.",
                resolution=f"Supported bases are: {', '.join(sorted(supported_bases))}.",
            )

        invalid_parts = [
            part
            for part in self.get_parts_snippet()
            if not part.startswith(f"{self.name}/")
        ]
        if invalid_parts:
            raise errors.ExtensionError(
                f"Extension {self.name!r} defines invalid part names: "
                f"{', '.join(repr(part) for part in invalid_parts)}.",
                resolution=f"Prefix extension part names with '{self.name}/'.",
            )

    def apply(self, yaml_data: dict[str, Any]) -> None:
        """Apply this extension to the project data in place.

        Applications can override this to apply additional snippet sections.
        """
        for key, value in self.get_root_snippet().items():
            yaml_data[key] = merge_snippet(yaml_data.get(key), value)

        parts = yaml_data.setdefault("parts", {})
        for part_name, part in parts.items():
            if not isinstance(part, dict):
                continue
            snippet = self.get_part_snippet(
                part_name=part_name, plugin_name=part.get("plugin")
            )
            for key, value in snippet.items():
                part[key] = merge_snippet(part.get(key), value)

        for part_name, part in self.get_parts_snippet().items():
            parts.setdefault(part_name, copy.deepcopy(part))
