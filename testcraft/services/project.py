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
"""Testcraft project service."""

from typing import Any

from craft_application.services import project
from typing_extensions import override


class ProjectService(project.ProjectService):
    """A service for handling access to the project."""

    @override
    def _app_preprocess_project(  # type: ignore[override]
        self,
        project: dict[str, Any],
        *,
        build_on: str,
        build_for: str,
        platform: str,
    ) -> None:
        """Apply extensions to the project."""
        self._services.get("extension").apply_extensions(
            project,
            project_root=self.resolve_project_file_path().parent,
            platform=platform,
        )
