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
"""Extension-related commands."""

from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

import craft_cli
from craft_cli import emit
from typing_extensions import override

from craft_application import util
from craft_application.commands import base

if TYPE_CHECKING:
    import argparse


def _format_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    """Format rows as a left-aligned text table."""
    widths = [max(len(cell) for cell in column) for column in zip(headers, *rows)]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
        for row in (headers, *rows)
    )


class ListExtensionsCommand(base.AppCommand):
    """List the extensions available to the application."""

    name = "list-extensions"
    help_msg = "List available extensions."
    overview = textwrap.dedent(
        """
        List the available extensions and the bases they support.
        """
    )
    common = True

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Print a table of the available extensions."""
        rows = [
            (
                info.name,
                ", ".join(info.bases) or "all",
                "yes" if info.experimental else "no",
            )
            for info in self._services.get("extension").list_extensions()
        ]
        emit.message(
            _format_table(("Extension", "Supported bases", "Experimental"), rows)
        )


class ExpandExtensionsCommand(base.AppCommand):
    """Show the project with its extensions applied."""

    name = "expand-extensions"
    help_msg = "Expand the extensions in the project file."
    overview = textwrap.dedent(
        """
        Apply the extensions declared in the project file and print the
        resulting project.
        """
    )
    common = True

    @override
    def needs_project(self, parsed_args: argparse.Namespace) -> bool:
        return True

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--platform",
            type=str,
            metavar="name",
            default=None,
            help="Platform to expand the extensions for",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Print the project with its extensions applied."""
        project_service = self._services.get("project")
        project = project_service.get_raw()
        self._services.get("extension").apply_extensions(
            project,
            project_root=project_service.resolve_project_file_path().parent,
            platform=parsed_args.platform,
        )
        emit.message(util.dump_yaml(project))


def get_extensions_command_group() -> craft_cli.CommandGroup:
    """Return the command group containing extension-related commands."""
    return craft_cli.CommandGroup(
        "Extensions", [ListExtensionsCommand, ExpandExtensionsCommand]
    )
