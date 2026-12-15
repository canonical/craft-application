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

from typing import TYPE_CHECKING, Any

from craft_application.extensions import Extension, merge_snippet_into
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Sequence


class WitchcraftExtension(Extension):
    """Base class for Witchcraft extensions.

    In addition to the standard snippets, Witchcraft extensions can provide a
    snippet that is merged into every component in the project. This shows how
    an app adds its own snippet section, like Snapcraft's app snippet.

    The ``components`` key is specific to Witchcraft; it isn't part of the shared
    project model.
    """

    def get_component_snippet(self, *, component_name: str) -> dict[str, Any]:
        """Return the snippet to merge into an existing component.

        :param component_name: The name of the component.
        :returns: The keys and values to merge into the component.
        """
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
            if snippet:
                merge_snippet_into(components, component_name, snippet)


class PotionExtension(WitchcraftExtension):
    """Extension for brewing potions, using every kind of snippet."""

    extension_name = "potion"

    @staticmethod
    @override
    def get_supported_bases() -> Sequence[str]:
        # Every base the spread tests run on.
        return (
            "ubuntu@20.04",
            "ubuntu@22.04",
            "ubuntu@24.04",
            "ubuntu@26.04",
            "ubuntu@26.10",
        )

    @staticmethod
    @override
    def is_experimental(base: str) -> bool:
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
