# This file is part of craft-application.
#
# Copyright 2024 Canonical Ltd.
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
# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Configuration model for craft applications."""

from __future__ import annotations

import pydantic
from craft_cli import EmitterMode


class ConfigModel(pydantic.BaseModel):
    """The configuration model for the app.

    This model informs the config service what configuration items are available
    to the application.
    """

    verbosity_level: EmitterMode = EmitterMode.BRIEF
    """The verbosity level for the app."""
    debug: bool = False
    """Whether the application is in debug mode."""
    build_environment: str | None = None
    """The build environment to use for this app.

    Defaults to unset, can also be set as ``host`` to enable destructive mode.
    """
    secrets: str

    platform: str | None = None
    """The platform for which to build."""
    build_for: str | None = None
    """The target architecture for which to build."""
    build_on: str | None = None
    """The architecture on which to build.

    In managed mode, the provider is instructed to use the requested architecture.
    In destructive mode, the requested architecture must match the host architecture.
    """

    parallel_build_count: int
    """The parallel build count to send to Craft Parts.

    Supersedes any value set in ``max_parallel_build_count``.
    """
    max_parallel_build_count: int
    """The maximum parallel build count to send to Craft Parts.

    If this value is set but ``parallel_build_count`` is not, the smaller of
    ``max_parallel_build_count`` or the number of processor cores available to the
    app process is used. If unset, the number of processor cores available is used.
    """
    lxd_remote: str = "local"
    """The LXD remote to use if using the LXD provider."""
    launchpad_instance: str = "production"
    """The Launchpad instance to use for remote builds."""

    idle_mins: pydantic.NonNegativeInt | None = None
    """How long the container used by lifecycle steps remains active after the app exits.

    If unset, this defaults to exiting synchronously before the app exits.
    """

    enable_experimental_extensions: bool = False
    """Allow projects to use extensions that are experimental on their base."""

    experimental_monorepo: bool = False
    """Enable monorepo support, mounting the git working tree root as the build root.

    When True and the app sets ``allow_git_build_root``, the git root is mounted
    in the managed instance instead of the project directory, giving the build
    access to shared code outside the project directory.
    """

    pkgproxy: bool | str = False
    """Whether to use the pkgproxy package cache in the build environment.

    Set to ``true`` to use pkgproxy running on this machine, or set to a
    ``host:port`` string to use a pkgproxy reachable at that address. The
    build environment's LXD project is pointed at the proxy with
    ``pkgproxyctl``; this requires the LXD provider and pkgproxy installed
    on the host. The fetch-service supersedes this option: when it is
    active, pkgproxy is not used.

    When the app runs as a snap, a ``configure`` hook applies (or undoes)
    the setup when this item is set with ``snap set``. Otherwise the setup
    is applied at build time. The applied setup is marked on the LXD
    project; removing the option makes the next build or hook undo it.
    Setups applied by the user by hand are never modified.
    """
