# This file is part of craft_application.
#
# Copyright 2023 Canonical Ltd.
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
"""Error classes for craft-application.

All errors inherit from craft_cli.CraftError.
"""

from __future__ import annotations

import os
from textwrap import dedent
from typing import TYPE_CHECKING, Any, Literal, cast

import craft_platforms
import yaml
from craft_cli import CraftError
from craft_providers import bases

from craft_application.util.error_formatting import format_pydantic_errors
from craft_application.util.string import humanize_list

if TYPE_CHECKING:  # pragma: no cover
    import pathlib
    from collections.abc import Collection, Sequence

    import craft_parts
    import pydantic
    from typing_extensions import Self


class PathInvalidError(CraftError, OSError):
    """Error that the given path is not usable."""


class ProjectFileError(CraftError):
    """Errors to do with the project file or directory."""


class TestFileError(CraftError):
    """Errors to do with the test config file or the deprecated spread.yaml file."""

    __test__ = False


class ProjectGenerationError(CraftError):
    """Errors to do with prime project generation."""


class ProjectFileMissingError(ProjectFileError, FileNotFoundError):
    """Error finding project file."""


class ProjectDirectoryMissingError(ProjectFileError, FileNotFoundError):
    """The project directory doesn't exist."""

    def __init__(
        self,
        directory: pathlib.Path,
        *,
        details: str | None = None,
        resolution: str | None = None,
        docs_url: str | None = None,
        doc_slug: str | None = None,
    ) -> None:
        super().__init__(
            f"Project directory missing: {directory}",
            details=details,
            resolution=resolution,
            docs_url=docs_url,
            logpath_report=False,
            reportable=False,
            retcode=os.EX_NOINPUT,
            doc_slug=doc_slug,
        )


class ProjectDirectoryTypeError(ProjectFileError, FileNotFoundError):
    """The project directory is not a directory."""

    def __init__(
        self,
        directory: pathlib.Path,
        *,
        details: str | None = None,
        resolution: str | None = None,
        docs_url: str | None = None,
        doc_slug: str | None = None,
    ) -> None:
        super().__init__(
            f"Given project directory path is not a directory: {directory}",
            details=details,
            resolution=resolution,
            docs_url=docs_url,
            logpath_report=False,
            reportable=False,
            retcode=os.EX_NOINPUT,
            doc_slug=doc_slug,
        )


class ProjectFileInvalidError(ProjectFileError):
    """Error that the project file is valid YAML, but not a valid project file."""

    def __init__(
        self,
        project_data: object,
        *,
        resolution: str | None = None,
        docs_url: str | None = None,
        doc_slug: str | None = None,
    ) -> None:
        super().__init__(
            "Invalid project file.",
            details=f"Project file should be a YAML mapping, not {type(project_data).__name__!r}",
            resolution=resolution,
            docs_url=docs_url,
            logpath_report=False,
            reportable=False,
            retcode=os.EX_NOINPUT,
            doc_slug=doc_slug,
        )


class YamlError(CraftError, yaml.YAMLError):
    """Craft-cli friendly version of a YAML error."""

    @classmethod
    def from_yaml_error(cls, filename: str, error: yaml.YAMLError) -> Self:
        """Convert a pyyaml YAMLError to a craft-application YamlError."""
        message = f"error parsing {filename!r}"
        if isinstance(error, yaml.MarkedYAMLError):
            message += f": {error.problem}"
        details = str(error)
        return cls(
            message,
            details=details,
            resolution=f"Ensure {filename} contains valid YAML",
        )


class CraftValidationError(CraftError):
    """Error validating project yaml."""

    @classmethod
    def from_pydantic(
        cls,
        error: pydantic.ValidationError,
        *,
        file_name: str = "yaml file",
        **kwargs: str | bool | int | None,
    ) -> Self:
        """Convert this error from a pydantic ValidationError.

        :param error: The pydantic error to convert
        :param file_name: An optional file name of the malformed yaml file
        :param doc_slug: The optional slug to this error's docs.
        :param kwargs: additional keyword arguments get passed to CraftError
        """
        message = format_pydantic_errors(error.errors(), file_name=file_name)
        return cls(message, **cast(dict[str, Any], kwargs))


class PartsLifecycleError(CraftError):
    """Error during parts processing."""

    @classmethod
    def from_parts_error(cls, err: craft_parts.PartsError) -> Self:
        """Shortcut to create a PartsLifecycleError from a PartsError."""
        return cls(
            message=err.brief,
            details=err.details,
            resolution=err.resolution,
            doc_slug=err.doc_slug,
        )

    @classmethod
    def from_os_error(cls, err: OSError) -> Self:
        """Create a PartsLifecycleError from an OSError."""
        message = (
            f"{err.filename}: {err.strerror}" if err.filename else str(err.strerror)
        )
        details = err.__class__.__name__
        if err.filename:
            details += f": filename: {err.filename!r}"
        if err.filename2:
            details += f", filename2: {err.filename2!r}"
        return cls(message, details=details)


class SecretsCommandError(CraftError):
    """Error when rendering a build-secret."""

    def __init__(
        self, host_directive: str, error_message: str, *, doc_slug: str | None = None
    ) -> None:
        message = f'Error when processing secret "{host_directive}"'
        details = f"Command output: {error_message}"
        super().__init__(message=message, details=details, doc_slug=doc_slug)


class SecretsFieldError(CraftError):
    """Error when using a build-secret in a disallowed field."""

    def __init__(
        self, host_directive: str, field_name: str, *, doc_slug: str | None = None
    ) -> None:
        message = (
            f'Build secret "{host_directive}" is not allowed on field "{field_name}"'
        )
        super().__init__(message=message, doc_slug=doc_slug)


class SecretsManagedError(CraftError):
    """A secret value was not found while in managed mode."""

    def __init__(self, host_directive: str, *, doc_slug: str | None = None) -> None:
        message = (
            f'Build secret "{host_directive}" was not found in the managed environment.'
        )
        super().__init__(message=message, doc_slug=doc_slug)


class PlatformDefinitionError(CraftError):
    """Errors with the platform definitions."""


class InvalidPlatformError(PlatformDefinitionError):
    """The selected build plan platform is invalid."""

    def __init__(
        self,
        platform: str,
        all_platforms: Sequence[str],
        *,
        doc_slug: str | None = None,
    ) -> None:
        message = f"Platform {platform!r} not found in the project definition."
        platforms_str = ", ".join(repr(platform) for platform in all_platforms)
        details = f"Valid platforms are: {platforms_str}."

        super().__init__(message=message, details=details, doc_slug=doc_slug)


class ArchitectureNotInPlatformError(PlatformDefinitionError):
    """The selected architecture is not available in the selected platform."""

    def __init__(
        self,
        build_key: Literal["build-on", "build-for"],
        build_for: str,
        platform: str,
        build_fors: Collection[str],
        *,
        docs_url: str | None = None,
        doc_slug: str | None = None,
    ) -> None:
        super().__init__(
            f"Platform {platform!r} does not contain {build_key!r} {build_for}.",
            details=f"Valid {build_key!r} values: {humanize_list(build_fors, 'and')}",
            reportable=False,
            docs_url=docs_url,
            doc_slug=doc_slug,
        )


class EmptyBuildPlanError(CraftError):
    """The build plan filtered out all possible builds."""

    def __init__(self, *, doc_slug: str | None = None) -> None:
        message = "No build matches the current execution environment."
        resolution = (
            "Check the project's 'platforms' declaration, and the "
            "'--platform' and '--build-for' parameters."
        )

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class MultipleBuildsError(CraftError):
    """The build plan contains multiple possible builds."""

    def __init__(
        self,
        matching_builds: Sequence[craft_platforms.BuildInfo] | None = None,
        *,
        doc_slug: str | None = None,
    ) -> None:
        message = "Multiple builds match the current platform"
        if matching_builds:
            message += ": " + humanize_list(
                [build.platform for build in matching_builds],
                conjunction="and",
            )
        message += "."
        resolution = 'Check the "--platform" and "--build-for" parameters.'

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class IncompatibleBaseError(CraftError):
    """The build plan's base is incompatible with the host environment."""

    def __init__(
        self,
        host_base: craft_platforms.DistroBase | bases.BaseName,
        build_base: craft_platforms.DistroBase | bases.BaseName,
        *,
        artifact_type: str = "artifact",
        doc_slug: str | None = None,
    ) -> None:
        if isinstance(host_base, bases.BaseName):
            host_base = craft_platforms.DistroBase(
                distribution=host_base.name, series=host_base.version
            )
        if isinstance(build_base, bases.BaseName):
            build_base = craft_platforms.DistroBase(
                distribution=build_base.name, series=build_base.version
            )
        host_pretty = f"{host_base.distribution.title()} {host_base.series}"
        build_pretty = f"{build_base.distribution.title()} {build_base.series}"

        message = (
            f"{build_pretty} builds cannot be performed on this {host_pretty} system."
        )
        details = (
            "Builds must be performed on a specific system to ensure that the "
            f"final {artifact_type}'s binaries are compatible with the intended "
            "execution environment."
        )
        resolution = "Run a managed build, or run on a compatible host."
        retcode = os.EX_CONFIG

        super().__init__(
            message=message,
            details=details,
            resolution=resolution,
            retcode=retcode,
            doc_slug=doc_slug,
        )


class IncompatibleBuildOnError(CraftError):
    """The build plan's build-on architecture is incompatible with the host."""

    def __init__(
        self,
        host_arch: craft_platforms.DebianArchitecture,
        build_on: craft_platforms.DebianArchitecture,
        *,
        doc_slug: str | None = None,
    ) -> None:
        message = (
            f"Builds for architecture {build_on!r} cannot be performed on this "
            f"{host_arch!r} system."
        )
        resolution = "Run a managed build, or run on a compatible host."

        super().__init__(
            message=message,
            resolution=resolution,
            retcode=os.EX_CONFIG,
            doc_slug=doc_slug,
        )


class InvalidParameterError(CraftError):
    """Invalid parameter or environment variable."""

    def __init__(
        self, parameter: str, value: str, *, doc_slug: str | None = None
    ) -> None:
        message = f"Value '{value}' is invalid for parameter {parameter!r}."

        super().__init__(message=message, doc_slug=doc_slug)


class RemoteBuildError(CraftError):
    """Errors related to remote builds."""


class CancelFailedError(RemoteBuildError):
    """Builds could not be cancelled."""

    def __init__(  # (too many arguments)
        self,
        builds: Sequence[str],
        *,
        resolution: str | None = None,
        docs_url: str | None = None,
        logpath_report: bool = True,
        reportable: bool = True,
        retcode: int = 1,
        doc_slug: str | None = None,
    ) -> None:
        if len(builds) == 1:
            message = "Build could not be cancelled."
        else:
            message = f"{len(builds)} builds could not be cancelled."

        details = "\n".join(builds)

        super().__init__(
            message,
            details=details,
            resolution=resolution,
            docs_url=docs_url,
            logpath_report=logpath_report,
            reportable=reportable,
            retcode=retcode,
            doc_slug=doc_slug,
        )


class FetchServiceError(CraftError):
    """Errors related to the fetch-service."""


class InitError(CraftError):
    """Errors related to initializing a project."""


class ArtifactCreationError(CraftError):
    """Errors to do with artifact file generation."""


class StateServiceError(CraftError):
    """Errors related to the state service."""


class UbuntuProError(CraftError):
    """Base Exception class for ProServices."""


class UbuntuProApiError(UbuntuProError):
    """Base class for exceptions raised during Ubuntu Pro Api calls."""


class InvalidUbuntuProStateError(UbuntuProError):
    """Base class for exceptions raised during Ubuntu Pro validation."""


class UbuntuProNotSupportedError(UbuntuProError):
    """Raised when Ubuntu Pro client is not supported on the base or build base."""


class UbuntuProClientNotFoundError(UbuntuProApiError):
    """Raised when Ubuntu Pro client was not found on the system."""

    def __init__(self, path: str, *, doc_slug: str | None = None) -> None:
        message = f"The Ubuntu Pro client was not found on the system at '{path}'"

        super().__init__(message=message, doc_slug=doc_slug)


class UbuntuProDetachedError(InvalidUbuntuProStateError):
    """Raised when Ubuntu Pro is not attached, but Pro services were requested."""

    def __init__(self, *, doc_slug: str | None = None) -> None:
        message = "Ubuntu Pro is requested, but was found detached."
        resolution = "Attach Ubuntu Pro to continue. See 'pro' command for details."

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class UbuntuProAttachedError(InvalidUbuntuProStateError):
    """Raised when Ubuntu Pro is attached, but Pro services were not requested."""

    def __init__(self, *, doc_slug: str | None = None) -> None:
        message = "Ubuntu Pro is not requested, but was found attached."
        resolution = "Detach Ubuntu Pro to continue. See 'pro' command for details."

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class InvalidUbuntuProServiceError(InvalidUbuntuProStateError):
    """Raised when the requested Ubuntu Pro service is not supported or invalid."""

    def __init__(
        self, invalid_services: set[str] | None, *, doc_slug: str | None = None
    ) -> None:
        invalid_services_str = ", ".join(sorted(invalid_services or set()))

        message = "Invalid Ubuntu Pro Services were requested."
        resolution = (
            "The services listed are either not supported by this application "
            "or are invalid Ubuntu Pro Services.\n"
            f"Invalid Services: {invalid_services_str}\n"
            "See '--pro' argument details for supported services."
        )

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class InvalidUbuntuProBaseError(InvalidUbuntuProStateError):
    """Raised when the requested base, (or build_base) do not support Ubuntu Pro Builds."""

    def __init__(
        self, base_type: str, base_name: str, *, doc_slug: str | None = None
    ) -> None:
        message = f"Ubuntu Pro builds are not supported on {base_name!r} {base_type}."
        resolution = f"Remove '--pro' argument or set {base_type} to a supported base."

        super().__init__(message=message, resolution=resolution, doc_slug=doc_slug)


class InvalidUbuntuProStatusError(InvalidUbuntuProStateError):
    """Raised when the incorrect set of Pro Services are enabled."""

    def __init__(
        self,
        requested_services: set[str] | None,
        available_services: set[str] | None,
        *,
        doc_slug: str | None = None,
    ) -> None:
        requested_services_set = requested_services or set()
        available_services_set = available_services or set()

        enable_services_str = ", ".join(
            sorted(requested_services_set - available_services_set)
        )
        disable_services_str = ", ".join(
            sorted(available_services_set - requested_services_set)
        )
        message = "Incorrect Ubuntu Pro services are enabled."
        details = ""

        if "container" in os.environ:
            resolution = ""
            if enable_services_str or disable_services_str:
                resolution += "Enable or disable the following services.\n"
            if enable_services_str:
                resolution += f"Enable: {enable_services_str}\n"
            if disable_services_str:
                resolution += f"Disable: {disable_services_str}\n"
            resolution += "See 'pro' command for details."
        else:
            if app_name := os.environ.get("SNAP_INSTANCE_NAME"):
                resolution = f"Run '{app_name} clean' to reset Ubuntu Pro services."
            else:
                resolution = "Use the application's 'clean' command to reset Ubuntu Pro services."
            if requested_services:
                details += (
                    f"Requested services: {', '.join(sorted(requested_services))}"
                )
            if available_services:
                if details:
                    details += "\n"
                details += (
                    f"Available services: {', '.join(sorted(available_services))}"
                )

        super().__init__(
            message=message,
            details=details or None,
            resolution=resolution,
            doc_slug=doc_slug,
        )


class OriginUndefinedError(CraftError):
    """Error raised if there is no origin associated with the given package."""


class IncorrectPlaneSpecifiedError(CraftError):
    """Error raised if the plane specified by the user is incorrect.

    Differs from IncorrectPlaneError in that this originates from the user.
    """

    def __init__(self, plane: str, *, details: str | None = None) -> None:
        super().__init__(
            f"Incorrect plane {plane!r} specified",
            resolution="Check the plane spelling and run the command again.",
            details=details,
        )


class ProjectIsNotRepositoryError(CraftError):
    """Error raised if the project is not a valid git repository."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"Project '{name}' is not a repository.",
            resolution=(
                """Initialize the git repository in the current working directory."""
            ),
        )


class RepositoryWithoutOriginError(CraftError):
    """Error raised if repository does not have 'origin' remote."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"Project {name!r} does not have 'origin' remote.",
            resolution=dedent(
                """
                Use --create to create a new origin or set the origin before re-trying

                git remote add origin <url-to-the-origin-remote>
                """
            ).strip(),
        )


class DirtyRepositoryError(CraftError):
    """Error raised if repository is in 'dirty' state."""

    def __init__(self, name: str, remote: str) -> None:
        super().__init__(
            f"Project {name!r} repository is dirty.",
            resolution=f"Commit your changes and push them to {remote!r} before proceeding",
        )


class CommitNotFoundInRemoteError(CraftError):
    """Error raised if commit is not available in the remote repository."""

    def __init__(self, short_sha: str, remote: str) -> None:
        super().__init__(
            f"Commit {short_sha!r} is not available in remote {remote!r}.",
            resolution=f"Push your changes to {remote!r} before proceeding",
        )


class StoreRemoteExistsError(CraftError):
    """Error raised if repository has a 'store' remote already."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"Package {name!r} has already been setup: found 'store' remote",
            resolution="Remove or rename 'store' remote before re-trying.",
        )


class StoreRemoteUnavailableError(CraftError):
    """Error raised if 'store' remote is not available."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"Package {name!r} does not have store remote.",
            resolution="Run 'setup-origin' before using this command.",
        )


class CommitWorkflowTimeoutError(CraftError):
    """Error raised if commit-workflow times out."""


class UserAlreadyLoggedInError(CraftError):
    """Error raised if user is already logged in."""
