#  This file is part of craft-application.
#
#  Copyright 2024-2026 Canonical Ltd.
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
"""Unit tests for Source Store commands."""

import argparse
import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import dedent
from typing import Any, cast
from unittest.mock import MagicMock, Mock, call

import pytest
import pytest_mock
from craft_application import application, errors, models, services
from craft_application.commands import source_store
from craft_application.commands.source_store import (
    _EMPTY_ITEM,
    BuildSetLogsCommand,
    BuildSetsCommand,
    CommitCommand,
    LoginCommand,
    LogoutCommand,
    PromoteCommitCommand,
    _shorten_str,
    flatten_buildset,
    flatten_buildsets,
)
from craft_application.errors import UserAlreadyLoggedInError
from craft_application.services.sourcestore.auth import (
    get_publisher_gateway_url,
    get_store_login_url,
)
from craft_application.services.sourcestore.source_store_service import (
    DEFAULT_PERMISSIONS,
    DEFAULT_TTL,
    SourceStoreService,
)
from craft_application.util import get_hostname
from craft_application.util.cli import format_timestamp
from craft_cli.pytest_plugin import RecordingEmitter
from craft_store.creds import DeveloperToken
from craft_store.endpoints import Package
from craft_store.errors import (
    CraftStoreError,
    UbuntuOneCredentialsError,
    UbuntuOneOtpRequiredError,
)
from craft_store.models import Plane
from craft_store.publisher import (
    BinaryRelease,
    Build,
    Buildset,
    BuildsetPackage,
    Channel,
    Error,
    Logs,
    Platform,
    Releases,
    Revision,
    SourceStoreOperationStatus,
    StoreEntityReference,
    Trigger,
)


@pytest.fixture
def commit_command(
    app_metadata, fake_services, fake_project: models.Project
) -> CommitCommand:
    """Commit Command."""
    fake_services.get("project").set(fake_project)
    return CommitCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


@pytest.fixture
def promote_commit_command(app_metadata, fake_services) -> PromoteCommitCommand:
    """PromoteCommit Command."""
    return PromoteCommitCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


@pytest.fixture
def login_command(app_metadata, fake_services) -> LoginCommand:
    """LoginCommand fixture."""
    return LoginCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


@pytest.fixture
def logout_command(app_metadata, fake_services) -> LogoutCommand:
    """LogoutCommand fixture."""
    return LogoutCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


@pytest.fixture
def buildsets_command(
    app_metadata, fake_services, fake_project: models.Project
) -> BuildSetsCommand:
    fake_services.get("project").set(fake_project)
    return BuildSetsCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


@pytest.fixture
def get_commit_command_args() -> Callable[
    [str, str | None, Plane | None],
    argparse.Namespace,
]:
    """Commit Command arguments."""

    def get_args(
        channel: str = "candidate/test-c",
        ref: str | None = "a1243b",
        plane: Plane | None = None,
    ) -> argparse.Namespace:
        return argparse.Namespace(
            ref=ref,
            channel=channel,
            plane=plane,
        )

    return get_args


@pytest.mark.parametrize(
    "ref",
    [
        None,
        "fake-branch",
        "v-fake-tag",
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    ],
)
def test_commit_command_parsed_args_correctly(
    ref: str,
    default_plane: Plane | None,
    fake_project,
    commit_command,
    get_commit_command_args,
    mocker,
) -> None:
    """Test if arguments are correctly passed to commit logic."""
    command_args = get_commit_command_args(ref=ref, plane=default_plane)
    patched_commit = mocker.patch.object(
        commit_command._services.source_store, "commit"
    )
    commit_command.run(command_args)
    patched_commit.assert_called_once_with(
        ref=command_args.ref,
        channel=command_args.channel,
        name=fake_project.name,
        plane=command_args.plane,
    )


def test_promote_commit_command_parsed_args_correctly(
    fake_project,
    promote_commit_command,
    get_commit_command_args,
    mocker,
) -> None:
    """Test if arguments are correctly passed to promote commit logic."""
    command_args = argparse.Namespace(
        package_name="starcraft-test",
        source_channel="2.0-on-plane-24.04/edge",
        plane="ubuntu/starcraft",
    )
    patched_promote = mocker.patch.object(
        promote_commit_command._services.source_store, "promote_commit"
    )
    promote_commit_command.run(command_args)
    patched_promote.assert_called_once_with(
        name="starcraft-test",
        source_channel="2.0-on-plane-24.04/edge",
        plane="ubuntu/starcraft",
    )


@pytest.fixture
def get_login_command_args() -> Callable[
    [],
    argparse.Namespace,
]:
    """Login Command arguments."""

    def get_args() -> argparse.Namespace:
        return argparse.Namespace()

    return get_args


@pytest.fixture
def patched_login_with(
    mocker: pytest_mock.MockFixture,
    source_store: SourceStoreService,
) -> pytest_mock.MockType:
    """Patch the Ubuntu One login to store fake macaroons, like the real one."""

    def fake_login_with(*args: Any, store_auth: Any, **kwargs: Any) -> None:
        store_auth.set_credentials('{"r": "root", "d": "discharge"}', force=True)

    return mocker.patch(
        "craft_application.services.sourcestore.source_store_service.UbuntuOneLogin.login_with",
        autospec=True,
        side_effect=fake_login_with,
    )


@pytest.fixture
def patched_with_ubuntu_one(
    mocker: pytest_mock.MockFixture,
    source_store: SourceStoreService,
) -> pytest_mock.MockType:
    """Patch the Ubuntu One gateway to swap the macaroons for a store token."""
    patched = mocker.patch(
        "craft_application.services.sourcestore.source_store_service.PublisherGateway.with_ubuntu_one"
    )
    patched.return_value.whoami.side_effect = lambda: (
        source_store._credential_storage.set_credentials("test-store-token", force=True)
    )
    return patched


@pytest.fixture
def patched_prompt(
    mocker: pytest_mock.MockFixture,
) -> pytest_mock.MockType:
    return mocker.patch(
        "craft_application.services.sourcestore.source_store_service.emit.prompt"
    )


@pytest.fixture
def patched_prompt_login(
    mocker: pytest_mock.MockFixture,
) -> pytest_mock.MockType:
    return mocker.patch(
        "craft_application.services.sourcestore.source_store_service.prompt_login",
        return_value=("test-email", "test-password"),
    )


def test_login_raises_if_credentials_are_available(
    get_login_command_args: Callable[[], argparse.Namespace],
    login_command: LoginCommand,
    source_store: SourceStoreService,
    patched_login_with: pytest_mock.MockType,
) -> None:
    source_store._credential_storage.set_credentials("Fake credentials")
    with pytest.raises(UserAlreadyLoggedInError) as exc:
        login_command.run(get_login_command_args())
    assert str(exc.value) == "Already logged in."
    assert (
        exc.value.resolution
        == f"Logout using the '{source_store._app.name} logout' command before proceeding."
    )
    patched_login_with.assert_not_called()


def test_login_stores_developer_token(
    get_login_command_args: Callable[[], argparse.Namespace],
    login_command: LoginCommand,
    source_store: SourceStoreService,
    patched_prompt_login: pytest_mock.MockType,
    patched_login_with: pytest_mock.MockType,
    patched_with_ubuntu_one: pytest_mock.MockType,
) -> None:
    login_command.run(get_login_command_args())

    patched_prompt_login.assert_called_once_with()
    patched_login_with.assert_called_once_with(
        "test-email",
        "test-password",
        base_url=get_publisher_gateway_url(),
        login_url=get_store_login_url(),
        application_name=source_store._credential_storage.application_name,
        store_auth=source_store._credential_storage,
        permissions=DEFAULT_PERMISSIONS,
        packages=None,
        ttl=DEFAULT_TTL,
    )
    patched_with_ubuntu_one.assert_called_once_with(
        base_url=get_publisher_gateway_url(),
        namespace=source_store.namespace,
        auth=source_store._credential_storage,
        client_description=f"{source_store._app.name}@{get_hostname()}",
    )
    stored = DeveloperToken.model_validate_json(
        source_store._credential_storage.get_credentials()
    )
    assert stored.macaroon == "test-store-token"


def test_login_with_packages_and_permissions(
    source_store: SourceStoreService,
    patched_prompt_login: pytest_mock.MockType,
    patched_login_with: pytest_mock.MockType,
    patched_with_ubuntu_one: pytest_mock.MockType,
) -> None:
    source_store.login(
        ttl=60,
        packages=[Package(package_name="my-rock", package_type="rock")],
        permissions=["package-view"],
    )

    assert patched_login_with.call_args.kwargs["packages"] == [
        {"type": "rock", "name": "my-rock"}
    ]
    assert patched_login_with.call_args.kwargs["permissions"] == ["package-view"]
    assert patched_login_with.call_args.kwargs["ttl"] == 60


def test_login_prompts_for_otp_if_required(
    get_login_command_args: Callable[[], argparse.Namespace],
    login_command: LoginCommand,
    source_store: SourceStoreService,
    patched_prompt: pytest_mock.MockType,
    patched_prompt_login: pytest_mock.MockType,
    patched_login_with: pytest_mock.MockType,
    patched_with_ubuntu_one: pytest_mock.MockType,
) -> None:
    fake_login_with = patched_login_with.side_effect
    patched_login_with.side_effect = [
        UbuntuOneOtpRequiredError(),
        fake_login_with,
    ]
    patched_prompt.return_value = "test-otp"

    login_command.run(get_login_command_args())

    patched_prompt.assert_called_once_with("Second-factor auth: ")
    assert patched_login_with.call_count == 2
    assert "otp" not in patched_login_with.call_args_list[0].kwargs
    assert patched_login_with.call_args_list[1].kwargs["otp"] == "test-otp"
    stored = DeveloperToken.model_validate_json(
        source_store._credential_storage.get_credentials()
    )
    assert stored.macaroon == "test-store-token"


def test_login_wrong_credentials(
    source_store: SourceStoreService,
    patched_prompt_login: pytest_mock.MockType,
    patched_login_with: pytest_mock.MockType,
    patched_with_ubuntu_one: pytest_mock.MockType,
) -> None:
    patched_login_with.side_effect = UbuntuOneCredentialsError(
        "Bad credentials", error_code="invalid-credentials"
    )

    with pytest.raises(UbuntuOneCredentialsError):
        source_store.login()

    patched_with_ubuntu_one.assert_not_called()
    source_store._credential_storage.ensure_no_credentials()


def test_login_exchange_fails(
    source_store: SourceStoreService,
    patched_prompt_login: pytest_mock.MockType,
    patched_login_with: pytest_mock.MockType,
    patched_with_ubuntu_one: pytest_mock.MockType,
) -> None:
    """A failed token exchange doesn't leave the Ubuntu One macaroons behind."""
    patched_with_ubuntu_one.return_value.whoami.side_effect = CraftStoreError(
        "Ubuntu One macaroon exchange failed."
    )

    with pytest.raises(CraftStoreError, match="exchange failed"):
        source_store.login()

    source_store._credential_storage.ensure_no_credentials()


@pytest.fixture
def get_logout_command_args() -> Callable[
    [],
    argparse.Namespace,
]:
    """Logout Command arguments."""

    def get_args() -> argparse.Namespace:
        return argparse.Namespace()

    return get_args


def test_logout_clears_credentials(
    logout_command: LogoutCommand,
    get_logout_command_args: Callable[[], argparse.Namespace],
) -> None:
    logout_command._services.source_store._credential_storage.set_credentials(
        "test-credentials"
    )
    logout_command.run(get_logout_command_args())

    logout_command._services.source_store._credential_storage.ensure_no_credentials()


def test_logout_without_credentials(
    logout_command: LogoutCommand,
    get_logout_command_args: Callable[[], argparse.Namespace],
) -> None:
    logout_command.run(get_logout_command_args())

    logout_command._services.source_store._credential_storage.ensure_no_credentials()


def get_buildsets_command_args(
    *,
    buildset_id: str | None = "buildset_id",
    commit: str | None = None,
    channel: str | None = None,
    revision: int | None = None,
    plane: str | None = None,
    limit: int = 50,
) -> argparse.Namespace:
    return argparse.Namespace(
        buildset_id=buildset_id,
        commit=commit,
        channel=channel,
        revision=revision,
        plane=plane,
        limit=limit,
    )


def get_test_builds(
    *,
    package_name: str,
    architectures: list[str],
    channel: Channel,
    status: SourceStoreOperationStatus,
    error_list: list[Error] | None = None,
    created_at: datetime,
    completed_at: datetime | None = None,
) -> list[Build]:
    if error_list is None:
        error_list = []
    return [
        Build(  # ty: ignore[pydantic-discarded-extra-argument]
            build_id=f"<test-build-{build_id}-{arch}>",
            buildset_id="<test-buildset-id>",
            binary_release=BinaryRelease(
                channel=channel,
                revision=build_id,
            ),
            platform=Platform(
                name="ubuntu",
                channel="24.10",
                architectures=[arch],
            ),
            logs=Logs(
                launchpad_build_url=f"http://fake.local/test-build-url/{build_id}-{arch}"
            ),
            status=status,
            error_list=error_list,
            created_at=created_at,
            completed_at=completed_at,
        )
        for build_id, arch in enumerate(architectures, start=3)
    ]


def get_test_buildset(
    *,
    package_name: str,
    buildset_id: str = "<test-buildset-id>",
    platforms: list[Platform] | None = None,
    triggers: list[Trigger] | None = None,
    channel: Channel | None = None,
    builds: list[Build] | None = None,
    package: BuildsetPackage | None = None,
    status: SourceStoreOperationStatus,
    error_list: list[Error] | None = None,
    created_at: datetime,
    completed_at: datetime | None = None,
) -> Buildset:
    if platforms is None:
        platforms = [
            Platform(
                name="ubuntu",
                channel="24.04",
                architectures=[
                    "amd64",
                    "arm64",
                ],
            )
        ]
    if error_list is None:
        error_list = []
    if channel is None:
        channel = Channel(
            name="test/edge",
            track="test",
            risk="edge",
        )
    if triggers is None:
        triggers = [Trigger(trigger_type="manual")]
    package = package or BuildsetPackage(
        package_type="test",
        package_id=f"{package_name}-1",
        name=package_name,
        commit_hash=f"test-{package_name}-commit",
        craft_version="1.2.1",
        craft_channel=channel,
    )
    if builds is None:
        builds = [
            Build(
                build_id="<test-build-id>",
                binary_release=BinaryRelease(channel=channel, revision=3),
                platform=platforms[0],
                logs=Logs(
                    build_log_download_url="http://fake.local/build.log",
                    fetch_service_metadata_download_url="http://fake.local/fetch-service.json",
                    launchpad_build_url="http://fake.local/test-build-url",
                ),
                status=status,
                error_list=error_list,
                created_at=created_at,
                completed_at=completed_at,
            ),
        ]
    return Buildset(
        buildset_id=buildset_id,
        platforms=platforms,
        package=package,
        triggers=triggers,
        builds=builds,
        created_at=created_at,
    )


def test_buildsets_with_buildset_id(
    fake_project,
    buildsets_command: BuildSetsCommand,
    source_store: SourceStoreService,
    craft_publisher_gw_client_mock: MagicMock,
) -> None:
    buildsets_args = get_buildsets_command_args()
    craft_publisher_gw_client_mock.get_buildsets.return_value = [
        get_test_buildset(
            package_name=fake_project.name,
            status=SourceStoreOperationStatus.RUNNING,
            created_at=datetime.now(timezone.utc),
        )
    ]
    buildsets_command.run(buildsets_args)
    craft_publisher_gw_client_mock.get_buildsets.assert_called_once_with(
        package_name=fake_project.name,
        buildset_id=buildsets_args.buildset_id,
        plane=source_store._plane,
        channel=None,
        commit_hash=None,
    )


@pytest.mark.parametrize(
    "filtering_args",
    [
        {},
        {"commit": "fake-commit"},
        {"commit": "fake-commit", "channel": "test/beta"},
        {"revision": 5, "channel": "test/beta"},
    ],
    ids=lambda p: f"{'-'.join(p)}",
)
def test_buildsets_with_filters(
    fake_project,
    buildsets_command: BuildSetsCommand,
    source_store: SourceStoreService,
    craft_publisher_gw_client_mock: MagicMock,
    filtering_args: dict[str, str | int],
) -> None:
    buildsets_args = get_buildsets_command_args(
        buildset_id=None,
        **filtering_args,  # ty: ignore[invalid-argument-type]
    )
    craft_publisher_gw_client_mock.get_buildsets.return_value = [
        get_test_buildset(
            package_name=fake_project.name,
            status=SourceStoreOperationStatus.RUNNING,
            created_at=datetime.now(timezone.utc),
        ),
    ]
    buildsets_command.run(buildsets_args)
    craft_publisher_gw_client_mock.get_buildsets.assert_called_once_with(
        buildset_id=None,
        package_name=fake_project.name,
        commit_hash=buildsets_args.commit,
        channel=buildsets_args.channel,
        plane=source_store._plane,
    )


def test_flattening_buildsets() -> None:
    """Test producing flattened row of build status."""
    current_time = datetime.now(timezone.utc)
    channel = Channel(name="test-other/candidate", track="test-other", risk="candidate")
    buildset = get_test_buildset(
        package_name="test-package",
        status=SourceStoreOperationStatus.RUNNING,
        created_at=current_time,
        channel=channel,
    )
    build = buildset.builds[0]

    flattened_buildset = list(flatten_buildset(buildset=buildset))

    binary_release = build.binary_release
    assert isinstance(binary_release, BinaryRelease)

    assert flattened_buildset == [
        (
            _shorten_str(buildset.buildset_id),
            _shorten_str(buildset.package.commit_hash),
            format_timestamp(current_time),
            f"{build.platform.name}@{build.platform.channel}",
            build.platform.architectures[0],
            "-",
            str(binary_release.revision),
            channel.name,
            cast(str, SourceStoreOperationStatus.RUNNING.value),
            "-",
        ),
    ]


@pytest.mark.parametrize(
    ("platform", "expected_str"),
    [
        pytest.param(
            Platform(name=None, channel=None, architectures=["armhf"]),
            _EMPTY_ITEM,
            id=_EMPTY_ITEM,
        ),
        pytest.param(
            Platform(name="ubuntu", channel="24.04", architectures=["amd64", "arm64"]),
            "ubuntu@24.04",
            id="ubuntu@24.04",
        ),
        pytest.param(
            Platform(name="core24", channel=None, architectures=["riscv"]),
            "core24",
            id="core24",
        ),
    ],
)
def test_undefined_platform(platform: Platform, expected_str: str) -> None:
    """Test producing build status for various platform definitions."""
    current_time = datetime.now(timezone.utc)
    channel = Channel(name="test-other/candidate", track="test-other", risk="candidate")
    buildset = get_test_buildset(
        package_name="test-package",
        status=SourceStoreOperationStatus.RUNNING,
        created_at=current_time,
        channel=channel,
        platforms=[platform],
    )
    build = buildset.builds[0]

    flattened_buildset = list(flatten_buildset(buildset=buildset))

    binary_release = build.binary_release
    assert isinstance(binary_release, BinaryRelease)

    assert flattened_buildset == [
        (
            _shorten_str(buildset.buildset_id),
            _shorten_str(buildset.package.commit_hash),
            format_timestamp(current_time),
            expected_str,
            platform.architectures[0],
            "-",
            str(binary_release.revision),
            channel.name,
            SourceStoreOperationStatus.RUNNING.value,
            "-",
        ),
    ]


def test_flattening_buildset_status_multiple_ongoing_builds(fake_project) -> None:
    current_time = datetime.now(timezone.utc)
    channel = Channel(name="test-other/candidate", track="test-other", risk="candidate")
    status = SourceStoreOperationStatus.RUNNING

    test_buildset = get_test_buildset(
        package_name=fake_project.name,
        channel=channel,
        created_at=current_time,
        status=status,
        builds=get_test_builds(
            package_name=fake_project.name,
            created_at=current_time,
            status=status,
            architectures=["riscv", "amd64", "arm64"],
            channel=channel,
        ),
    )

    flattened_buildset = list(flatten_buildset(buildset=test_buildset))

    expected_prefix = (
        _shorten_str(test_buildset.buildset_id),
        _shorten_str(test_buildset.package.commit_hash),
    )

    assert flattened_buildset == [
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "riscv",
            "-",
            "3",
            channel.name,
            status.value,
            "-",
        ),
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "amd64",
            "-",
            "4",
            channel.name,
            status.value,
            "-",
        ),
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "arm64",
            "-",
            "5",
            channel.name,
            status.value,
            "-",
        ),
    ]


def test_flattening_buildset_status_multiple_builds_various_state(fake_project) -> None:
    current_time = datetime.now(timezone.utc)
    finish_time = current_time + timedelta(minutes=12)
    channel = Channel(name="test-other/candidate", track="test-other", risk="candidate")
    status = SourceStoreOperationStatus.RUNNING

    builds = get_test_builds(
        package_name=fake_project.name,
        created_at=current_time,
        status=status,
        architectures=["riscv", "amd64", "arm64"],
        channel=channel,
    )

    builds[-1] = builds[-1].model_copy(
        update={
            "status": SourceStoreOperationStatus.SUCCEEDED,
            "completed_at": finish_time,
        }
    )

    test_buildset = get_test_buildset(
        package_name=fake_project.name,
        channel=channel,
        created_at=current_time,
        status=status,
        completed_at=finish_time,
        builds=builds,
    )

    flattened_buildset = list(flatten_buildset(buildset=test_buildset))

    expected_prefix = (
        _shorten_str(test_buildset.buildset_id),
        _shorten_str(test_buildset.package.commit_hash),
    )

    assert flattened_buildset == [
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "riscv",
            "-",
            "3",
            channel.name,
            status.value,
            "-",
        ),
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "amd64",
            "-",
            "4",
            channel.name,
            status.value,
            "-",
        ),
        (
            *expected_prefix,
            format_timestamp(current_time),
            "ubuntu@24.10",
            "arm64",
            "-",
            "5",
            channel.name,
            SourceStoreOperationStatus.SUCCEEDED.value,
            format_timestamp(finish_time),
        ),
    ]


@pytest.mark.parametrize(
    "status",
    SourceStoreOperationStatus,
)
def test_flattening_multiple_buildsets(status: SourceStoreOperationStatus) -> None:
    """Test producing flattened rows of buildsets."""
    current_time = datetime.now(timezone.utc)
    channel = Channel(name="test-other/candidate", track="test-other", risk="candidate")
    completed_at = None
    if status in (
        SourceStoreOperationStatus.FAILED,
        SourceStoreOperationStatus.SUCCEEDED,
    ):
        completed_at = current_time + timedelta(minutes=7)
    buildsets = [
        get_test_buildset(
            package_name="test-package",
            status=status,
            created_at=current_time,
            completed_at=completed_at,
            channel=channel,
        ),
        get_test_buildset(
            buildset_id="another-failed-buildset",
            package_name="test-package",
            status=SourceStoreOperationStatus.FAILED,
            platforms=[
                Platform(name="ubuntu", channel="fake", architectures=["riscv"])
            ],
            created_at=current_time,
            completed_at=completed_at,
            channel=channel,
        ),
    ]

    flattened_buildset = list(flatten_buildsets(buildsets))

    build = buildsets[0].builds[0]
    another_build = buildsets[1].builds[0]
    commit = _shorten_str(buildsets[0].package.commit_hash)
    binary_release = build.binary_release
    assert isinstance(binary_release, BinaryRelease)

    expected_completion = (
        _EMPTY_ITEM if completed_at is None else format_timestamp(completed_at)
    )

    assert flattened_buildset == [
        (
            _shorten_str(buildsets[0].buildset_id),
            commit,
            format_timestamp(current_time),
            f"{build.platform.name}@{build.platform.channel}",
            build.platform.architectures[0],
            _EMPTY_ITEM,
            str(binary_release.revision),
            channel.name,
            status.value,
            expected_completion,
        ),
        (
            _shorten_str(buildsets[1].buildset_id),
            commit,
            format_timestamp(current_time),
            f"{another_build.platform.name}@{another_build.platform.channel}",
            another_build.platform.architectures[0],
            _EMPTY_ITEM,
            str(binary_release.revision),
            channel.name,
            SourceStoreOperationStatus.FAILED,
            expected_completion,
        ),
    ]


@pytest.fixture
def buildset_logs_command(
    app_metadata, fake_services, fake_project: models.Project
) -> BuildSetLogsCommand:
    fake_services.get("project").set(fake_project)
    return BuildSetLogsCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


def get_buildset_logs_command_args(
    *,
    buildset_id: str,
    channel: str = "latest/edge",
    plane: Plane | None = None,
    download: bool = False,
) -> argparse.Namespace:
    return argparse.Namespace(
        buildset_id=buildset_id, channel=channel, plane=plane, download=download
    )


@pytest.mark.parametrize("buildset_id", ["buildset-a", "buildset-b", "non-existent"])
def test_buildset_logs_command_show(
    fake_project,
    buildset_logs_command: BuildSetLogsCommand,
    source_store: SourceStoreService,
    craft_publisher_gw_client_mock: MagicMock,
    buildset_id: str,
) -> None:
    args = get_buildset_logs_command_args(
        buildset_id=buildset_id,
        channel="testcraft/test-edge",
    )
    craft_publisher_gw_client_mock.get_buildsets.return_value = [
        get_test_buildset(
            package_name=fake_project.name,
            status=SourceStoreOperationStatus.RUNNING,
            created_at=datetime.now(timezone.utc),
        )
    ]
    buildset_logs_command.run(args)
    craft_publisher_gw_client_mock.get_buildsets.assert_called_once_with(
        buildset_id=buildset_id,
        package_name=fake_project.name,
        commit_hash=None,
        channel=args.channel,
        plane=source_store._plane,
    )


@pytest.mark.parametrize(
    "buildset_id",
    [
        "buildset-a",
    ],
)
def test_buildset_logs_command_download(
    fake_project,
    buildset_logs_command: BuildSetLogsCommand,
    source_store: SourceStoreService,
    craft_publisher_gw_client_mock: MagicMock,
    buildset_id: str,
    mocker,
    emitter,
    default_plane: Plane | None,
) -> None:
    args = get_buildset_logs_command_args(
        buildset_id=buildset_id, download=True, plane=default_plane
    )
    craft_publisher_gw_client_mock.get_buildsets.return_value = [
        get_test_buildset(
            package_name=fake_project.name,
            status=SourceStoreOperationStatus.RUNNING,
            created_at=datetime.now(timezone.utc),
        )
    ]
    mocked_download = mocker.patch.object(source_store, "_download")
    buildset_logs_command.run(args)

    craft_publisher_gw_client_mock.get_buildsets.assert_called_once_with(
        buildset_id=buildset_id, package_name=fake_project.name, plane=default_plane
    )

    assert mocked_download.mock_calls == [
        call("http://fake.local/build.log", Path("buildset-a-amd64-build.txt")),
        call(
            "http://fake.local/fetch-service.json", Path("buildset-a-amd64-report.json")
        ),
    ]

    emitter.assert_message("Downloaded 2 files:")

    expected_message = dedent("""
        * Architecture: amd64
          - buildset-a-amd64-build.txt
          - buildset-a-amd64-report.json
    """).strip()
    emitter.assert_message(expected_message)


def get_create_buildset_command_args(
    *,
    channel: str = "test/edge",
    plane: Plane | None = None,
) -> argparse.Namespace:
    return argparse.Namespace(channel=channel, plane=plane)


@pytest.fixture
def create_buildset_command(
    app_metadata: application.AppMetadata,
    fake_services: services.ServiceFactory,
    fake_project: models.Project,
) -> source_store.CreateBuildsetCommand:
    fake_services.get("project").set(fake_project)  # ty: ignore[missing-attribute]
    return source_store.CreateBuildsetCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


def test_create_buildset_no_buildsets_created(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
) -> None:
    args = get_create_buildset_command_args()
    craft_publisher_gw_client_mock.create_buildset.return_value = []
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_message("No buildsets were created")


def test_create_buildset_single_buildset(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    default_plane: Plane | None,
    emitter: RecordingEmitter,
) -> None:
    test_buildset = "test-buildset"
    args = get_create_buildset_command_args(plane=default_plane)
    craft_publisher_gw_client_mock.create_buildset.return_value = [
        StoreEntityReference(id=test_buildset),
    ]
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_message(
        f"Run '{create_buildset_command._app.name} buildsets "
        f"--buildset-id {source_store._shorten_str(test_buildset)} --channel "
        f"{args.channel}' to track the binary releases"
    )


def test_create_buildset_multiple_buildsets(
    create_buildset_command: source_store.CreateBuildsetCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
) -> None:
    test_buildsets = ["1buildset", "2buildset", "3buildset"]
    args = get_create_buildset_command_args()
    craft_publisher_gw_client_mock.create_buildset.return_value = [
        StoreEntityReference(id=test_buildset) for test_buildset in test_buildsets
    ]
    assert create_buildset_command.run(args) is None, "Command executed with problems"
    emitter.assert_debug(f"Created {len(test_buildsets)} buildsets")
    emitter.assert_progress(
        "Run following commands to track the binary releases:\n",
        permanent=True,
    )
    emitter.assert_message(
        "\n".join(
            f"  {create_buildset_command._app.name} buildsets"
            f" --buildset-id {source_store._shorten_str(test_buildset)}"
            f" --channel {args.channel}"
            for test_buildset in test_buildsets
        )
    )


def get_args(*, channel: str = "craft/edge", plane: str | None) -> list[str]:
    args = ["--channel", channel]
    if plane:
        args.extend(["--plane", plane])
    return args


@pytest.mark.parametrize(
    "plane",
    ["craft/public", "craft/security", "a/b", "ubuntu/test"],
)
def test_parsing_plane_arg(
    create_buildset_command: source_store.CreateBuildsetCommand,
    plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    create_buildset_command.fill_parser(parser)

    parsed = parser.parse_args(get_args(plane=plane))
    assert isinstance(parsed.plane, source_store.Plane)


@pytest.mark.parametrize(
    "incorrect_plane",
    ["craft", "  ", "ubuntu", "a/b/c"],
)
def test_rejecting_incorrect_plane_arg(
    create_buildset_command: source_store.CreateBuildsetCommand,
    incorrect_plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    create_buildset_command.fill_parser(parser)

    with pytest.raises(
        errors.IncorrectPlaneSpecifiedError,
        match=f"Incorrect plane {incorrect_plane!r} specified",
    ):
        _ = parser.parse_args(get_args(plane=incorrect_plane))


def get_status_command_args(
    *,
    package_name: str,
) -> argparse.Namespace:
    return argparse.Namespace(name=package_name)


@pytest.fixture
def fake_bin_releases(sourcestore_data_dir: Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((sourcestore_data_dir / "status_bin_response.json").read_text()),
    )


@pytest.fixture
def fake_rock_releases(sourcestore_data_dir: Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((sourcestore_data_dir / "status_rock_response.json").read_text()),
    )


@pytest.fixture
def fake_releases(fake_bin_releases: dict[str, Any]) -> Releases:
    return Releases.model_validate(fake_bin_releases)


@pytest.fixture
def status_command(
    app_metadata: application.AppMetadata,
    fake_services: services.ServiceFactory,
) -> source_store.StatusCommand:
    return source_store.StatusCommand(
        {
            "app": app_metadata,
            "services": fake_services,
        }
    )


def test_status_command(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_releases: Releases,
) -> None:
    args = get_status_command_args(package_name=fake_project.name)
    craft_publisher_gw_client_mock.list_releases.return_value = fake_releases
    assert status_command.run(args) is None, "Command executed with problems"


def test_generating_version_map(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_rock_releases: dict[str, Any],
) -> None:
    bin_releases = Releases.model_validate(fake_rock_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "rock-sha-full", "Commit was not discovered"
    version_map = status_command._create_version_map(releases=bin_releases)
    assert len(version_map) == 1
    _bin_release = version_map[("latest/edge", "amd64")]
    assert _bin_release.revision == "1"
    assert _bin_release.arch == "amd64"


def test_populating_channel_data_single_release(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    fake_rock_releases: dict[str, Any],
) -> None:
    bin_releases = Releases.model_validate(fake_rock_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "rock-sha-full", "Commit was not discovered"
    version_map = status_command._populate_channel_data(releases=bin_releases)
    assert len(version_map) == 4

    assert version_map == [
        [
            "latest",  # Track
            "amd64",  # Arch
            "stable",  # Channel
            "-",  # Version
            "-",  # Revision
            "-",  # Commit
            "-",  # Progress
            "-",  # Expire at
        ],
        [
            "",
            "",
            "candidate",
            "-",
            "-",
            "-",
            "-",
            "-",
        ],
        [
            "",
            "",
            "beta",
            "-",
            "-",
            "-",
            "-",
            "-",
        ],
        [
            "",
            "",
            "edge",
            "-",
            "1",
            "rock-sh",
            "-",
            "-",
        ],
    ]


@pytest.fixture
def expected_bin_status_map(sourcestore_data_dir: Path) -> str:
    return (sourcestore_data_dir / "status_bin_output.txt").read_text().rstrip()


def test_populating_channel_data_complex_releases(
    fake_project: models.Project,
    status_command: source_store.StatusCommand,
    craft_publisher_gw_client_mock: Mock,
    emitter: RecordingEmitter,
    fake_bin_releases: dict[str, Any],
    expected_bin_status_map: str,
) -> None:
    bin_releases = Releases.model_validate(fake_bin_releases)
    bin_revision = bin_releases.revisions[0]
    assert isinstance(bin_revision, Revision)
    assert bin_revision.craft is not None
    assert bin_revision.craft.commit == "commit3-full-sha", "Commit was not discovered"

    args = get_status_command_args(package_name=fake_project.name)
    craft_publisher_gw_client_mock.list_releases.return_value = bin_releases
    assert status_command.run(args) is None, "Command should finish without problems"

    emitter.assert_message(expected_bin_status_map)
