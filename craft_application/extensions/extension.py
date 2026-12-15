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
from typing import TYPE_CHECKING, Any, ClassVar, final

import craft_platforms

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
    # Only None means unset; explicit values such as False, 0 or "" are kept.
    if existing is None:
        return copy.deepcopy(snippet)

    if isinstance(existing, list) and isinstance(snippet, list):
        merged = copy.deepcopy(snippet) + existing
        if all(isinstance(item, str) for item in merged):
            # Remove duplicate strings, keeping the first of each.
            # dict.fromkeys() keeps the order, unlike set().
            return list(dict.fromkeys(merged))
        return merged

    if isinstance(existing, dict) and isinstance(snippet, dict):
        for key, value in snippet.items():
            existing[key] = merge_snippet(existing.get(key), value)
        return existing

    return existing


def merge_snippet_into(
    mapping: dict[str, Any], name: str, snippet: dict[str, Any]
) -> None:
    """Merge an extension snippet into one entry of a mapping, in place.

    The entry is copied before merging, as several entries can share one mapping
    through a YAML alias, and a snippet meant for one must not change the others.

    :param mapping: The mapping containing the entry, such as the project's parts.
    :param name: The name of the entry to merge into.
    :param snippet: The keys and values provided by the extension.
    """
    entry = copy.deepcopy(mapping[name])
    for key, value in snippet.items():
        entry[key] = merge_snippet(entry.get(key), value)
    mapping[name] = entry


class Extension(abc.ABC):
    """Base class from which all extensions inherit.

    Extensions can add snippets to the project root, modify existing parts and
    add new parts. Applications that need other kinds of snippets, such as
    Snapcraft's app snippet, can subclass this class, add a ``get_*_snippet()``
    method and override :meth:`apply` to merge it with :func:`merge_snippet_into`.

    Supported bases and experimental status are both checked against
    :attr:`project_base`.

    :ivar project_root: The directory containing the project file.
    :ivar yaml_data: A copy of the raw project as it was before this extension.
    :ivar app_name: The name of the application.
    :ivar platform: The name of the platform being processed, or None if no
        platform was selected.
    """

    extension_name: ClassVar[str]
    """The name of the extension, as used in a project file.

    Every extension class must set this, and register itself under the same name.
    """

    def __init__(
        self,
        *,
        project_root: Path,
        yaml_data: dict[str, Any],
        app_name: str,
        platform: str | None = None,
    ) -> None:
        self.project_root = project_root
        self.yaml_data = yaml_data
        self.app_name = app_name
        self.platform = platform

    @staticmethod
    @abc.abstractmethod
    def get_supported_bases() -> Sequence[str]:
        """Return the bases this extension supports.

        :returns: The supported bases. An empty sequence means all bases.
        """

    @staticmethod
    @abc.abstractmethod
    def is_experimental(base: str) -> bool:
        """Return whether this extension is experimental for the given base.

        This is only called if the project has a base.

        :param base: The project's base, from :attr:`project_base`.
        :returns: True if the extension is experimental on this base.
        """

    def get_root_snippet(self) -> dict[str, Any]:
        """Return the snippet to merge into the root of the project.

        :returns: The keys and values to merge into the project root.
        """
        return {}

    def get_part_snippet(
        self,
        *,
        part_name: str,  # noqa: ARG002 (for subclasses)
        plugin_name: str | None,  # noqa: ARG002 (for subclasses)
    ) -> dict[str, Any]:
        """Return the snippet to merge into an existing part.

        :param part_name: The name of the part.
        :param plugin_name: The part's plugin, or None if it doesn't declare one.
        :returns: The keys and values to merge into the part.
        """
        return {}

    def get_parts_snippet(self) -> dict[str, Any]:
        """Return new parts to add to the project.

        Part names must be created with :meth:`get_part_name`.

        :returns: A mapping of part names to part definitions.
        """
        return {}

    @property
    def project_base(self) -> str | None:
        """The base that supported bases and experimental status are checked against.

        This is the project's ``base``, never its ``build-base``, so an extension
        that supports ``bare`` accepts a ``bare`` project.

        If the project doesn't declare a ``base``, as in Charmcraft projects with
        multi-base platforms, this is the base of the platform being processed. It
        comes from the platform's first ``build-for`` value, such as
        ``ubuntu@26.04:amd64``, or from the platform's name if the platform has no
        definition.

        This is None if neither the project nor the platform declares a base.
        """
        base = self.yaml_data.get("base")
        if base:
            return str(base)

        platforms = self.yaml_data.get("platforms")
        if not self.platform or not isinstance(platforms, dict):
            return None
        if self.platform not in platforms:
            return None
        platform = platforms[self.platform]
        build_for: Any = self.platform
        if isinstance(platform, dict):
            build_for = platform.get("build-for") or self.platform
        if isinstance(build_for, list):
            build_for = build_for[0] if build_for else None
        if not isinstance(build_for, str):
            return None
        try:
            distro_base, _ = craft_platforms.parse_base_and_architecture(build_for)
        except ValueError:
            # Invalid platforms are reported when the project is validated.
            return None
        return str(distro_base) if distro_base else None

    @property
    def _part_name_separator(self) -> str:
        """The separator between the extension name and its part names.

        This is '.' on every base. Applications that need another separator,
        such as '/' on older bases, override this.
        """
        return "."

    def get_part_name(self, part: str) -> str:
        """Return the full name of a part added by this extension.

        :param part: The name of the part within this extension.
        :returns: The part name, prefixed with the extension name.
        """
        return f"{self.extension_name}{self._part_name_separator}{part}"

    @final
    def validate(self) -> None:
        """Validate that the extension is compatible with the project.

        Applications add their own checks by overriding :meth:`_validate`.

        The supported bases are checked against :attr:`project_base`. Like in
        Rockcraft, if the project has no base, the base checks are skipped, and
        the extension service doesn't check whether the extension is
        experimental. The part names are always checked.

        :raises ExtensionError: If the base is unsupported or part names are invalid.
        """
        base = self.project_base
        supported_bases = self.get_supported_bases()
        # An empty list of supported bases means the extension supports all bases,
        # and a project without a base has nothing to check.
        if base is not None and supported_bases and base not in supported_bases:
            raise errors.ExtensionError(
                f"Extension {self.extension_name!r} does not support base {base!r}.",
                resolution=f"Supported bases are: {', '.join(sorted(supported_bases))}.",
            )

        prefix = f"{self.extension_name}{self._part_name_separator}"
        invalid_parts = [
            part for part in self.get_parts_snippet() if not part.startswith(prefix)
        ]
        if invalid_parts:
            raise errors.ExtensionError(
                f"Extension {self.extension_name!r} defines invalid part names: "
                f"{', '.join(repr(part) for part in invalid_parts)}.",
                resolution=f"Prefix extension part names with {prefix!r}.",
            )

        self._validate()

    def _validate(self) -> None:  # noqa: B027 (optional hook for subclasses)
        """Run extension-specific validation.

        :raises ExtensionError: If the extension can't be used with the project.
        """

    def apply(self, yaml_data: dict[str, Any]) -> None:
        """Apply this extension to the project data in place.

        Parts the project already defines are never replaced by the extension's
        new parts.

        Applications can override this to apply additional snippet sections.

        :param yaml_data: The raw project data to modify.
        """
        for key, value in self.get_root_snippet().items():
            yaml_data[key] = merge_snippet(yaml_data.get(key), value)

        parts = yaml_data.setdefault("parts", {})
        for part_name, part in list(parts.items()):
            if not isinstance(part, dict):
                continue
            snippet = self.get_part_snippet(
                part_name=part_name, plugin_name=part.get("plugin")
            )
            if snippet:
                merge_snippet_into(parts, part_name, snippet)

        for part_name, part in self.get_parts_snippet().items():
            parts.setdefault(part_name, copy.deepcopy(part))
