#  This file is part of craft-application.
#
#  Copyright 2024-2025 Canonical Ltd.
#
#  This program is free software: you can redistribute it and/or modify it
#  under the terms of the GNU Lesser General Public License version 3, as
#  published by the Free Software Foundation.
#
#  This program is distributed in the hope that it will be useful, but WITHOUT
#  ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
#  SATISFACTORY QUALITY, or A PARTICULAR PURPOSE.
#  See the GNU Lesser General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Commands related to the Source Store."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from craft_cli import emit
from craft_store import errors as cs_errors
from craft_store.errors import IncorrectPlaneError
from craft_store.models import Plane
from craft_store.publisher import (
    Build,
    Buildset,
    Releases,
    Revision,
)
from overrides import override
from tabulate import tabulate

from craft_application import errors
from craft_application.commands.base import AppCommand
from craft_application.util.cli import format_timestamp

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Sequence
    from datetime import datetime

    from craft_application.services.sourcestore.source_store_service import (
        SourceStoreService,
    )


def get_source_store_commands() -> Sequence[type[_SourceCommand]]:
    """Get all commands related to Source Store."""
    return [
        RegisterCommand,
        SetupOriginCommand,
        CloneCommand,
        CommitCommand,
        CreateBuildsetCommand,
        BuildSetsCommand,
        BuildSetLogsCommand,
        PromoteCommitCommand,
        StatusCommand,
        RevisionsCommand,
        LoginCommand,
        LogoutCommand,
    ]


_EMPTY_ITEM = "-"
_LOWER_RISK_FALLBACK = "↑"


class _SourceCommand(AppCommand):
    """Super class for Source Store commands, giving the access to sourcestore service."""

    conflict_resolution: Literal["override", "skip"] = "override"
    """Whether to use this command if a Source Store context is available."""

    @property
    def source_store_service(self) -> SourceStoreService:
        return self._services.get("source_store")


def _plane(plane: str | None) -> Plane | None:
    if plane is None:
        return None

    try:
        return Plane.from_str(plane)
    except IncorrectPlaneError as err:
        raise errors.IncorrectPlaneSpecifiedError(plane) from err


class _PlaneAwareCommand(_SourceCommand):
    """Command that accept plane as a named parameter."""

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)  # ty: ignore[invalid-argument-type]
        parser.add_argument(
            "--plane",
            help="The target plane.",
            default=None,
            type=_plane,
        )


class CommitCommand(_PlaneAwareCommand):
    """Commit source to the store for a package."""

    always_load_project: bool = True

    name = "commit"

    help_msg = "Publishes a new revision of your project."

    overview = textwrap.dedent(
        """
        Publishes a new revision or promotes an existing revision of your project.

        The new revision must continue from the current revision's git history.

        If you're promoting an existing revision, the target channel must be at least as
        stable as the revision's current channel, and the revision's dependencies must
        be at least as stable as the target channel."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)
        parser.add_argument(
            "ref",
            type=str,
            nargs="?",
            help=(
                "The Git commit, tag, or branch to be released to the target channel. "
                "If omitted, the latest revision on the channel is built."
            ),
        )
        parser.add_argument(
            "--channel",
            type=str,
            required=True,
            help="The channel to revise, formatted as <track>/<risk>[/<branch>].",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        project = self._services.get("project").get()
        workflow_data = self.source_store_service.commit(
            name=project.name,
            ref=parsed_args.ref,
            channel=parsed_args.channel,
            plane=parsed_args.plane,
        )
        if workflow_data is None:
            emit.message("Commit aborted")
            return
        emit.message(
            f"Run '{self._app.name} {BuildSetsCommand.name} "
            f"--buildset-id {_shorten_str(workflow_data.buildset_id)} "
            f"--channel {parsed_args.channel}' to track the binary releases"
        )


class PromoteCommitCommand(_PlaneAwareCommand):
    """Promote a commit from a channel to the next lower risk."""

    always_load_project: bool = False

    name = "promote-commit"

    help_msg = "Promote a commit from a channel to the next lower risk."

    overview = textwrap.dedent(
        """
        The 'promote-commit' command promotes a commit that has already been previously
        released to a channel to the next lower risk for that channel's track. It otherwise
        behaves the same as the 'commit' command, triggering builds that can be monitored
        with the 'buildsets' command.
        """
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)
        parser.add_argument(
            "package_name",
            type=str,
            help="The name of the package.",
        )
        parser.add_argument(
            "--from-channel",
            type=str,
            required=True,
            dest="source_channel",
            help="The channel from which the commit is to be promoted, formatted as <track>/<risk>.",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        workflow_data = self.source_store_service.promote_commit(
            name=parsed_args.package_name,
            source_channel=parsed_args.source_channel,
            plane=parsed_args.plane,
        )
        message = (
            "To track the binary release, run "
            f"'{self._app.name} {BuildSetsCommand.name} "
            f"--buildset-id {_shorten_str(workflow_data.buildset_id)} "
            f"--channel {workflow_data.channel_name}'"
        )
        if parsed_args.plane:
            message += f" --plane {parsed_args.plane}"
        emit.message(message)


class RegisterCommand(_SourceCommand):
    """Command to register name in specific store."""

    name = "register"
    help_msg = "Creates a project in the store."
    overview = textwrap.dedent(
        """
        Creates a project in the store. The project is tied to your developer
        account."""
    )

    conflict_resolution = "skip"

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        # make this value optional and discoverable from project context
        parser.add_argument(
            "name",
            type=str,
            help="The project name to register. Must be globally unique to the store.",
        )
        parser.add_argument(
            "--private",
            action="store_true",
            help="Prevent non-collaborators from accessing the project.",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        _ = self.source_store_service.register_name(
            name=parsed_args.name,
            private=parsed_args.private,
        )
        emit.message(f"Registered {parsed_args.name!r}")


class RevisionsCommand(_SourceCommand):
    """Command to get information about resource."""

    name = "revisions"

    help_msg = "Lists a project's revisions."

    overview = textwrap.dedent(
        """
        Lists a project's revisions, with their supported architectures, version, and
        commit SHA."""
    )

    @override
    def needs_project(self, parsed_args: argparse.Namespace) -> bool:
        if parsed_args.name is None:
            emit.progress("Inferring name from project file.", permanent=True)
            return True
        return False

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        parser.add_argument(
            "name",
            type=str,
            help=(
                "The project to list the revisions of. If omitted, revisions of "
                "the project in the current working directory are shown."
            ),
            nargs="?",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        pkg_name = self._get_name(parsed_args)
        emit.progress(f"Querying package revisions for {pkg_name!r}")
        revisions = self.source_store_service.list_revisions(package_name=pkg_name)
        headers = [
            "Rev.",
            "Created",
            "Arches",
            "Version",
            "Commit",
            "Channels",
        ]

        def _get_commit(rev: Revision) -> str:
            if rev.craft is None:
                return _EMPTY_ITEM
            if (commit := rev.craft.commit) is not None:
                return _shorten_str(commit)
            return _EMPTY_ITEM

        revisions_data = [
            (
                revision.revision,
                format_timestamp(revision.created_at),
                _EMPTY_ITEM,
                revision.version or _EMPTY_ITEM,
                _get_commit(revision),
                _EMPTY_ITEM,
            )
            for revision in sorted(revisions, key=lambda r: r.revision, reverse=True)
        ]

        if not revisions_data:
            emit.message(f"No revisions found for {pkg_name!r}.")
            return

        table = tabulate(
            revisions_data,
            headers=headers,
            tablefmt="plain",
            numalign="left",
            disable_numparse=[
                headers.index("Version"),
                headers.index("Commit"),
            ],
        )
        emit.message(table.strip())

    def _get_name(self, parsed_args: argparse.Namespace) -> str:
        """Take name from positional arg or fallback to project if not provided."""
        if parsed_args.name:
            return cast(str, parsed_args.name)
        project = self._services.get("project").get()
        return project.name


@dataclass
class _BinaryRelease:
    """Ephemeral class that carries information about a specific revision."""

    arch: str = _EMPTY_ITEM
    commit: str = _EMPTY_ITEM
    revision: str = _EMPTY_ITEM
    version: str = _EMPTY_ITEM
    expiration_date: datetime | None = None


class StatusCommand(_SourceCommand):
    """Command to get channel map of source releases."""

    name = "status"

    help_msg = "Summarizes a project's latest information."

    overview = textwrap.dedent(
        """
        Summarizes a project's latest information.

        You must be an owner or collaborator on a project to view its status."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        parser.add_argument(
            "name",
            type=str,
            help=(
                "The project to summarize. If omitted, the status of the project "
                "in the current working directory is shown."
            ),
            nargs="?",
        )

    @override
    def needs_project(self, parsed_args: argparse.Namespace) -> bool:
        if parsed_args.name is None:
            emit.progress("Inferring name from project file.", permanent=True)
            return True
        return False

    def _create_version_map(
        self,
        *,
        releases: Releases,
    ) -> dict[tuple[str, str], _BinaryRelease]:
        """Create mapping between channel name, revision and binary release."""
        commit = _EMPTY_ITEM
        revision_to_commit: dict[str, str] = {}
        revision_to_version: dict[str, str] = {}

        for rev in releases.revisions:
            revision = str(rev.revision)
            commit = _EMPTY_ITEM
            if isinstance(rev, Revision) and rev.craft is not None:
                commit = rev.craft.commit or _EMPTY_ITEM
            revision_to_commit[revision] = commit
            revision_to_version[revision] = rev.version or _EMPTY_ITEM

        version_map: dict[tuple[str, str], _BinaryRelease] = {}
        for channel_map_item in releases.channel_map:
            revision = str(channel_map_item.revision)
            commit = revision_to_commit.get(revision, _EMPTY_ITEM)
            version = revision_to_version.get(revision, _EMPTY_ITEM)
            architecture = channel_map_item.architecture or _EMPTY_ITEM
            *_, arch = architecture.rsplit("#", maxsplit=1)
            version_map[(channel_map_item.channel, arch)] = _BinaryRelease(
                arch=arch,
                revision=revision,
                commit=_shorten_str(commit),
                version=version,
                expiration_date=channel_map_item.expiration_date,
            )

        return version_map

    def _populate_channel_data(
        self,
        *,
        releases: Releases,
    ) -> list[list[str]]:
        """Create a table of elements to be printed by tabulate."""
        version_map = self._create_version_map(releases=releases)

        tracks = list({channel.track: None for channel in releases.package.channels})
        channels = list(dict.fromkeys(releases.package.channels))
        architectures = list({arch: None for (_, arch) in version_map})

        channel_map_data: list[list[str]] = []
        empty_release = _BinaryRelease()
        for track in tracks:
            track_entry = track
            for debian_arch in architectures:
                arch_entry = debian_arch
                # clear fallback once new architecture is processed
                fallback_revision = None
                for channel in (
                    channel for channel in channels if channel.track == track
                ):
                    channel_branch_str = (
                        f"/{channel.branch}" if channel.branch is not None else ""
                    )
                    channel_short_name = channel.risk + channel_branch_str
                    default_release = None if channel.branch else empty_release
                    if binary_release := version_map.get(
                        (channel.name, debian_arch),
                        default_release,
                    ):
                        # only record fallbacks from the non-branch channels
                        if (
                            channel.branch is None
                            and binary_release.revision != _EMPTY_ITEM
                        ):
                            fallback_revision = binary_release.revision
                        expiration_date = (
                            format_timestamp(binary_release.expiration_date)
                            if binary_release.expiration_date is not None
                            else "-"
                        )
                        revision = binary_release.revision
                        version = binary_release.version

                        # check if channel has fallback revision available
                        if revision == _EMPTY_ITEM and fallback_revision is not None:
                            revision = _LOWER_RISK_FALLBACK
                            version = _LOWER_RISK_FALLBACK

                        channel_map_data.append(
                            [
                                track_entry,
                                arch_entry,
                                channel_short_name,
                                version,
                                revision,
                                binary_release.commit,
                                _EMPTY_ITEM,
                                expiration_date,
                            ]
                        )
                        arch_entry = ""
                        track_entry = ""
        return channel_map_data

    def _get_name(self, parsed_args: argparse.Namespace) -> str:
        """Take name from positional arg or fallback to project if not provided."""
        if parsed_args.name:
            return cast(str, parsed_args.name)
        project = self._services.get("project").get()
        return project.name

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        pkg_name = self._get_name(parsed_args)
        emit.progress("Querying for status of releases")
        releases = self.source_store_service.list_releases(package_name=pkg_name)
        channel_map_data = self._populate_channel_data(releases=releases)
        headers = [
            "Track",
            "Arch",
            "Channel",
            "Version",
            "Revision",
            "Commit",
            "Progress",
            "Expires at",
        ]

        if not channel_map_data:
            emit.message(f"No releases found for {pkg_name!r}.")
            return

        table = tabulate(
            channel_map_data,
            headers=headers,
            tablefmt="plain",
            numalign="left",
            disable_numparse=[
                headers.index("Version"),
                headers.index("Commit"),
            ],
        )

        emit.message(table.strip())


class CloneCommand(_PlaneAwareCommand):
    """Clone sources from selected package channel."""

    name = "clone"

    help_msg = "Downloads a project's source code."

    overview = textwrap.dedent(
        """
        Downloads a project's source code."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)
        parser.add_argument(
            "name",
            type=str,
            help="The project to download the source of.",
        )
        parser.add_argument(
            "path",
            type=Path,
            nargs="?",
            default=None,
            help="The download's destination directory. Defaults to './<name>'.",
        )
        parser.add_argument(
            "--channel",
            type=str,
            required=True,
            help=(
                "The channel to download the project source from, formatted as "
                "<track>/<risk>[/<branch>]."
            ),
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        cloning_path = parsed_args.path
        if cloning_path is None:
            cloning_path = Path(parsed_args.name)

        pkg_name = parsed_args.name
        channel = parsed_args.channel
        self.source_store_service.clone(
            name=pkg_name,
            cloning_path=cloning_path,
            channel=channel,
            plane=parsed_args.plane,
        )
        emit.message(
            f"Successfully cloned '{self.source_store_service.namespace}:{pkg_name}' (channel: {channel}) to {cloning_path}"
        )


class BuildSetLogsCommand(_PlaneAwareCommand):
    """Command to get logs for the given buildset."""

    always_load_project: bool = True

    name = "buildset-logs"

    help_msg = "Shows a buildset's status and build logs."

    overview = textwrap.dedent(
        """
        Shows a buildset's status and build logs."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)
        parser.add_argument(
            "buildset_id",
            type=str,
            help=(
                "The buildset's identifier. This identifier is found in the first "
                "column of the 'buildsets' command output."
            ),
        )
        parser.add_argument(
            "--channel",
            type=str,
            help=(
                "The buildset's original channel, formatted as "
                "<track>/<risk>[/<branch>]."
            ),
            default=None,
        )
        parser.add_argument(
            "--download",
            help="Download the logfiles instead of showing the status.",
            action="store_true",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        emit.progress("Querying buildsets")
        emit.debug(str(parsed_args))
        if parsed_args.download:
            self._download_buildset_logs(parsed_args)
        else:
            self._show_buildset_logs(parsed_args)

    def _show_buildset_logs(self, parsed_args: argparse.Namespace) -> None:
        project = self._services.get("project").get()
        buildsets = self.source_store_service.get_buildsets(
            buildset_id=parsed_args.buildset_id,
            package_name=project.name,
            channel=parsed_args.channel,
            plane=parsed_args.plane,
        )

        headers = [
            "Commit",
            "When",
            "Arch",
            "Status",
            "Build logs",
        ]
        buildsets_rows: list[tuple[str, ...]] = []
        for buildset in buildsets:
            buildsets_rows.extend(get_buildset_logs_rows(buildset))

        if not buildsets_rows:
            emit.message("Buildset not found.")
            return

        table = tabulate(
            buildsets_rows,
            headers=headers,
            tablefmt="plain",
            numalign="left",
            disable_numparse=[headers.index("Commit")],
        )
        emit.message(table.rstrip())

    def _download_buildset_logs(self, parsed_args: argparse.Namespace) -> None:
        project = self._services.get("project").get()
        downloaded = self.source_store_service.download_logs(
            buildset_id=parsed_args.buildset_id,
            package_name=project.name,
            dest_dir=Path(),
            plane=parsed_args.plane,
        )
        if downloaded:
            total = sum(len(files) for files in downloaded.values())
            emit.message(f"Downloaded {total} files:")
            message: list[str] = []
            for arch in sorted(downloaded):
                message.append(f"* Architecture: {arch}")
                message.extend(
                    f"  - {file_path.name}" for file_path in downloaded[arch]
                )
            emit.message("\n".join(message))
        else:
            emit.message("No logs were found.")


class BuildSetsCommand(_PlaneAwareCommand):
    """Command to get info about ongoing build."""

    always_load_project: bool = True

    name = "buildsets"

    help_msg = "Shows the project's current buildsets."

    overview = textwrap.dedent(
        """
        Shows the current project's buildsets.

        Buildsets can be retrieved by channel, identifier, or their commit's long
        SHA."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add own parameters to the general parser."""
        super().fill_parser(parser)
        parser.add_argument(
            "--buildset-id",
            type=str,
            help="The identifier to query.",
        )
        parser.add_argument(
            "--channel",
            type=str,
            help="The channel to query, formatted as <track>/<risk>[/<branch>].",
            default=None,
        )
        parser.add_argument(
            "--commit",
            type=str,
            help="The long SHA of the commit to query.",
            default=None,
        )
        parser.add_argument(
            "--limit",
            type=int,
            help=(
                "The maximum number of rows to display in the output. Defaults to 50."
            ),
            default=50,
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        emit.progress("Querying buildsets")
        project = self._services.get("project").get()
        buildsets = self.source_store_service.get_buildsets(
            package_name=project.name,
            buildset_id=parsed_args.buildset_id,
            channel=parsed_args.channel,
            commit_hash=parsed_args.commit,
            plane=parsed_args.plane,
        )

        headers = [
            "Buildset",
            "Commit",
            "When",
            "Base",
            "Arch",
            "Version",
            "Revision",
            "Channel",
            "Status",
            "Completed at",
            "Build logs",
        ]
        buildsets_rows = flatten_buildsets(buildsets)

        if not buildsets_rows:
            emit.message("No buildsets found.")
            return

        table = tabulate(
            buildsets_rows,
            headers=headers,
            tablefmt="plain",
            numalign="left",
            disable_numparse=[
                headers.index("Buildset"),
                headers.index("Commit"),
                headers.index("Version"),
            ],
        )

        emit.message(table.rstrip())


class SetupOriginCommand(_PlaneAwareCommand):
    """Command to onboard existing project to Source Store."""

    always_load_project: bool = True

    name = "setup-origin"

    help_msg = "Establishes the project's origin repository."

    overview = textwrap.dedent(
        """
        Establishes the project's origin repository.

        From this repository, the store will fetch files for the initialization and
        maintenance of the project's golden copy.

        To set your fork of the project as the origin, include the --external option. To
        have the store create the origin repository, include the --create option."""
    )

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add specific parameters for the setup-origin command."""
        super().fill_parser(parser)
        setup_action = parser.add_mutually_exclusive_group(required=True)
        setup_action.add_argument(
            "--create",
            help="Have the store create the origin repository.",
            action="store_true",
        )
        setup_action.add_argument(
            "--external",
            help="Set your fork of the project on Launchpad as the origin repository.",
            action="store_true",
        )
        parser.add_argument(
            "--requires-pat",
            help=(
                "Provide a personal access token so that the store can access your "
                "fork of the project on Launchpad. You will be prompted for the token "
                "after running the command."
            ),
            action="store_true",
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        """Run the command."""
        emit.progress("Setting up the underlying repository.")
        project = self._services.get("project").get()
        create = parsed_args.create
        external = parsed_args.external
        requires_pat = parsed_args.requires_pat
        self.source_store_service.setup_origin(
            package_name=project.name,
            plane=parsed_args.plane,
            create=create,
            external=external,
            requires_pat=requires_pat,
        )
        emit.message(f"Origin set up successfully for {project.name}.")


class LoginCommand(_SourceCommand):
    """Command to login to Source Store."""

    name = "login"

    help_msg = "Authenticates your developer account on the current host."

    overview = textwrap.dedent(
        """
        Authenticates your developer account on the current host."""
    )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:  # noqa: ARG002
        """Run the command."""
        emit.progress("Log in to the Source Store.")
        try:
            self.source_store_service.login()
        except cs_errors.CredentialsAlreadyAvailable:
            raise errors.UserAlreadyLoggedInError(
                "Already logged in.",
                resolution=f"Logout using the '{self._app.name} {LogoutCommand.name}' command before proceeding.",
            )
        else:
            emit.message("Successfully logged in to the Source Store.")


class LogoutCommand(_SourceCommand):
    """Command to logout from Source Store."""

    name = "logout"

    help_msg = "De-authenticates your developer account on the current host."

    overview = textwrap.dedent(
        """
        De-authenticates your developer account on the current host."""
    )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:  # noqa: ARG002
        """Run the command."""
        emit.progress("Log out of the Source Store.")
        self.source_store_service.logout()
        emit.message("Successfully logged out.")


class CreateBuildsetCommand(_PlaneAwareCommand):
    """Command to create buildset for the released sources."""

    name = "create-buildset"

    help_msg = "Create new buildset for released sources."

    overview = textwrap.dedent(
        """
        Ask the store to create new buildset for the existing source channel."""
    )

    always_load_project = True

    @override
    def fill_parser(self, parser: argparse.ArgumentParser) -> None:
        """Add specific parameters for the create-buildset command."""
        super().fill_parser(parser)
        parser.add_argument(
            "--channel",
            help="Name of the source channel to create buildset for.",
            required=True,
        )

    @override
    def run(self, parsed_args: argparse.Namespace) -> None:
        project = self._services.get("project").get()
        channel = parsed_args.channel
        emit.progress(
            "This CLI is experimental and it is subject to change",
            permanent=True,
        )
        buildsets = self.source_store_service.create_buildset(
            package_name=project.name,
            channel=channel,
            plane=parsed_args.plane,
        )
        if not buildsets:
            emit.message("No buildsets were created")
        elif len(buildsets) == 1:
            buildset_id = buildsets[0]
            emit.message(
                f"Run '{self._app.name} {BuildSetsCommand.name} "
                f"--buildset-id {_shorten_str(buildset_id)} "
                f"--channel {parsed_args.channel}' to track the binary releases"
            )

        else:
            emit.debug(f"Created {len(buildsets)} buildsets")
            emit.progress(
                "Run following commands to track the binary releases:\n",
                permanent=True,
            )

            emit.message(
                "\n".join(
                    f"  {self._app.name} {BuildSetsCommand.name} "
                    f"--buildset-id {_shorten_str(buildset_id)} "
                    f"--channel {channel}"
                    for buildset_id in buildsets
                )
            )


def _get_commit_id(buildset: Buildset) -> str:
    return _shorten_str(buildset.package.commit_hash)


def _get_build_arch(build: Build) -> str:
    if build.platform.architectures:
        return build.platform.architectures[0]
    return _EMPTY_ITEM


def _get_build_revision(build: Build) -> str:
    if isinstance(build.binary_release, dict | None):
        return _EMPTY_ITEM
    return str(build.binary_release.revision)


def _get_build_target(build: Build) -> str:
    if isinstance(build.binary_release, dict | None):
        return _EMPTY_ITEM
    return build.binary_release.channel.name


def _get_build_base(build: Build) -> str:
    if build.platform:
        if build.platform.name is None and build.platform.channel is None:
            return _EMPTY_ITEM
        if build.platform.channel is None:
            return f"{build.platform.name}"
        return f"{build.platform.name}@{build.platform.channel}"
    return _EMPTY_ITEM


def _get_build_url(build: Build) -> str | None:
    logs_build_url = build.logs.launchpad_build_url
    if logs_build_url is None:
        return _EMPTY_ITEM
    return str(logs_build_url)


def _format_timestamp(timestamp: datetime | None) -> str:
    if timestamp is None:
        return _EMPTY_ITEM
    return format_timestamp(timestamp)


def _build_logs(build_logs: str | None) -> str:
    if build_logs is None:
        return _EMPTY_ITEM
    return build_logs


def _build_buildset_row(  # noqa: PLR0913
    *,
    buildset_id: str,
    source_rev: str,
    when: datetime | None,
    base: str = _EMPTY_ITEM,
    arch: str = _EMPTY_ITEM,
    version: str = _EMPTY_ITEM,
    revision: int | str = _EMPTY_ITEM,
    channel: str = _EMPTY_ITEM,
    status: str = _EMPTY_ITEM,
    completed_at: datetime | None,
) -> tuple[str, ...]:
    return (
        buildset_id,
        source_rev,
        _format_timestamp(when),
        base,
        arch,
        version,
        str(revision),
        channel,
        status,
        _format_timestamp(completed_at),
    )


def _shorten_str(val: str, *, limit: int = 7) -> str:
    """Shorten the given string to the set limit."""
    return val[:limit]


def _build_logs_row(
    *,
    src_rev: str,
    when: datetime,
    arch: str = _EMPTY_ITEM,
    status: str = _EMPTY_ITEM,
    build_logs: str | None = None,
) -> tuple[str, ...]:
    return (
        src_rev,
        _format_timestamp(when),
        arch,
        status,
        _build_logs(build_logs),
    )


def get_buildset_logs_rows(buildset: Buildset) -> list[tuple[str, ...]]:
    """Return a list of tuples that contains a table to display to the user."""
    buildset_logs_rows: list[tuple[str, ...]] = []
    for build in buildset.builds:
        when = build.created_at if build.completed_at is None else build.completed_at
        buildset_logs_rows.append(
            _build_logs_row(
                src_rev=_get_commit_id(buildset),
                when=when,
                arch=_get_build_arch(build),
                status=build.status.value,
                build_logs=_get_build_url(build),
            )
        )
    return buildset_logs_rows


def flatten_buildset(buildset: Buildset) -> Iterator[tuple[str, ...]]:
    """Return a list of tuples that contains a table to display to the user."""
    for build in buildset.builds:
        yield _build_buildset_row(
            buildset_id=_shorten_str(buildset.buildset_id),
            source_rev=_get_commit_id(buildset),
            when=build.created_at,
            base=_get_build_base(build),
            arch=_get_build_arch(build),
            revision=_get_build_revision(build),
            channel=_get_build_target(build),
            status=build.status.value,
            completed_at=build.completed_at,
        )


def flatten_buildsets(
    buildsets: list[Buildset],
) -> list[tuple[str, ...]]:
    """Return a list of tuples that contains a table to display to the user."""
    buildsets_rows: list[tuple[str, ...]] = []
    for buildset in buildsets:
        buildsets_rows.extend(flatten_buildset(buildset=buildset))
    return buildsets_rows
