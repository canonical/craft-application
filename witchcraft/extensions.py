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
"""Witchcraft extensions."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from craft_application.extensions import Extension, merge_snippet
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Sequence


class WitchcraftExtension(Extension):
    """Base class for Witchcraft extensions.

    In addition to the standard snippets, Witchcraft extensions can provide a
    snippet that is merged into every component in the project. This shows how
    an app adds its own snippet section, like Snapcraft's app snippet.
    """

    def get_component_snippet(self, *, component_name: str) -> dict[str, Any]:
        """Return the snippet to merge into an existing component."""
        del component_name
        return {}

    @override
    def apply(self, yaml_data: dict[str, Any]) -> None:
        super().apply(yaml_data)
        components = yaml_data.get("components")
        # Leave invalid data for the project model to report.
        if not isinstance(components, dict):
            return
        for component_name, component in list(components.items()):
            if not isinstance(component, dict):
                continue
            snippet = self.get_component_snippet(component_name=component_name)
            if not snippet:
                continue
            # Merge into a copy, as components can share a mapping through a
            # YAML alias.
            component_copy = copy.deepcopy(component)
            for key, value in snippet.items():
                component_copy[key] = merge_snippet(component_copy.get(key), value)
            components[component_name] = component_copy


class PotionExtension(WitchcraftExtension):
    """Extension for brewing potions, using every kind of snippet."""

    @staticmethod
    @override
    def get_supported_bases() -> Sequence[str]:
        return ()

    @staticmethod
    @override
    def is_experimental(base: str | None) -> bool:
        return False

    @override
    def get_root_snippet(self) -> dict[str, Any]:
        return {"title": "Potion Cauldron"}

    @override
    def get_part_snippet(
        self, *, part_name: str, plugin_name: str | None
    ) -> dict[str, Any]:
        brewing = self.get_part_name("brewing")
        # A user-defined part with the extension's part name replaces it, so it
        # mustn't be made to depend on itself.
        if part_name == brewing:
            return {}
        # Every other user part is brewed after the extension's own part.
        return {"after": [brewing]}

    @override
    def get_parts_snippet(self) -> dict[str, Any]:
        return {
            self.get_part_name("brewing"): {
                "plugin": "nil",
                "override-build": (
                    'echo "bubbling" > "${CRAFT_PART_INSTALL}/potion.txt"'
                ),
            }
        }

    @override
    def get_component_snippet(self, *, component_name: str) -> dict[str, Any]:
        return {"summary": f"A magical {component_name}"}
