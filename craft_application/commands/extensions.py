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
"""Commands for listing and expanding extensions.

These commands aren't added by default. Applications that use extensions add them
with :func:`get_extensions_command_group`.
"""

from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

from craft_cli import CommandGroup, emit
from tabulate import tabulate
from typing_extensions import override

from craft_application import errors, util
from craft_application.commands import base

if TYPE_CHECKING:  # pragma: no cover
    import argparse


def get_extensions_command_group() -> CommandGroup:
    """Get the optional group of extension commands."""
    return CommandGroup(
        "Extensions",
        [ListExtensionsCommand, ExtensionsCommand, ExpandExtensionsCommand],
    )


class ListExtensionsCommand(base.AppCommand):
    """List the available extensions and their bases."""

    name = "list-extensions"
    help_msg = "List available extensions for all supported bases"
    overview = textwrap.dedent(
        """
        List available extensions and their corresponding bases.
        """
    )
    common = True

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Print the available extensions and their bases."""
        extension_service = self._services.get("extension")
        rows: list[dict[str, str]] = []
        for name in extension_service.get_extension_names():
            extension_class = extension_service.get_extension_class(name)
            bases = sorted(extension_class.get_supported_bases())
            experimental = [b for b in bases if extension_class.is_experimental(b)]
            rows.append(
                {
                    "Extension name": name,
                    "Supported bases": ", ".join(bases),
                    "Experimental bases": ", ".join(experimental),
                }
            )

        if not rows:
            emit.message("No extensions are available.")
            return
        emit.message(tabulate(rows, headers="keys"))


class ExtensionsCommand(ListExtensionsCommand):
    """A hidden alias for ``list-extensions``."""

    name = "extensions"
    common = False
    hidden = True


class ExpandExtensionsCommand(base.AppCommand):
    """Print the project file with its extensions applied."""

    name = "expand-extensions"
    help_msg = "Expand the extensions in the project file"
    overview = textwrap.dedent(
        """
        Apply the extensions declared in the project file and print the
        resulting project file.

        This shows how the extensions change the project. Other processing,
        such as grammar and variable expansion, isn't applied.
        """
    )
    common = True

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        super().fill_parser(parser)  # ty: ignore[invalid-argument-type]
        parser.add_argument(
            "--platform",
            type=str,
            metavar="name",
            help="Platform to expand the extensions for",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Print the raw project with its extensions applied."""
        project_service = self._services.get("project")
        extension_service = self._services.get("extension")
        project = project_service.get_raw()

        platform: str | None = parsed_args.platform
        if platform is not None:
            platforms = project_service.get_platforms()
            if platform not in platforms:
                raise errors.InvalidPlatformError(platform, sorted(platforms))

        extension_service.apply_extensions(
            project,
            extension_service.get_declared_extensions(project),
            project_root=project_service.resolve_project_file_path().parent,
            platform=platform,
        )
        emit.message(util.dump_yaml(project).rstrip())
