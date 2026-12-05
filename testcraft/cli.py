# This file is part of craft_application.
#
# Copyright 2025 Canonical Ltd.
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU Lesser General Public License version 3, as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
# SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License along
# with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Command-line application entry point."""

from typing import Any

import craft_application
import craft_cli
from craft_application.commands import get_extensions_command_group
from craft_application.commands.lifecycle import (
    TestCommand,
)
from craft_providers.actions.snap_installer import Snap

from testcraft.application import TESTCRAFT
from testcraft.commands import LintCommand, StateCommand
from testcraft.services import register_services


def register_extensions() -> None:
    """Register Testcraft's extensions."""
    craft_application.services.ExtensionService.register(
        "testcraft-extension", "TestcraftExtension", module="testcraft.extensions"
    )


def register_commands(app: craft_application.Application) -> None:
    """Register extra commands for testcraft."""
    extensions_group = get_extensions_command_group()
    app.add_command_group(extensions_group.name, extensions_group.commands)
    app.add_command_group("Lifecycle", [TestCommand], ordered=True)
    app.add_command_group("Other", [LintCommand])
    app.add_command_group("State", [StateCommand])


def create_app() -> craft_application.Application:
    """Create the application.

    This is used both for running the app and for generating shell completion.
    This function is where the app should be configured before running it.
    """
    register_services()
    register_extensions()
    services = craft_application.ServiceFactory(app=TESTCRAFT)

    # Inject the core24 snap from the host instead of downloading it from the store.
    services.get_class("provider").register_snap(
        "core24",
        Snap(name="core24", channel=None),
    )
    services.get_class("provider").register_snap(
        "core24",
        Snap(name="core24", channel=None),
    )
    services.get_class("provider").register_snap(
        "python-runtime-core24-312",
        Snap(name="python-runtime-core24-312", channel=None),
    )

    app = craft_application.Application(TESTCRAFT, services=services)
    register_commands(app)
    return app


def get_completion_data() -> tuple[craft_cli.Dispatcher, dict[str, Any]]:
    """Get the app info for use with craft-cli's completion module."""
    app = create_app()

    return app._create_dispatcher(), app.app_config  # noqa: SLF001
