# This file is part of craft-application.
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
"""Tests for clone command."""

import argparse
from pathlib import Path
from unittest.mock import MagicMock, Mock, call

import pytest
import pytest_mock
from craft_application import errors, services
from craft_application.commands import source_store
from craft_application.commands.source_store import SetupOriginCommand
from craft_application.git import NO_PUSH_URL, GitRepo, is_repo
from craft_application.models.project import Project
from craft_store import errors as cs_errors
from craft_store.models import Plane
from craft_store.publisher import (
    ORIGIN_REMOTE_NAME,
    STORE_REMOTE_NAME,
    UPSTREAM_REMOTE_NAME,
    Remote,
)

pytestmark = [pytest.mark.slow]


@pytest.fixture
def clone_command(app_metadata, fake_services) -> source_store.CloneCommand:
    return source_store.CloneCommand({"app": app_metadata, "services": fake_services})


@pytest.fixture
def new_tmp_path(
    empty_project_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.chdir(empty_project_dir)
    return empty_project_dir


@pytest.fixture
def patched_channel_parser(mocker: pytest_mock.MockerFixture) -> pytest_mock.MockType:
    return mocker.patch(
        "craft_application.services.sourcestore.source_store_service._parse_channel"
    )


@pytest.fixture
def hello_as_store_repository(
    fake_store: Remote, hello_repository_lp_url: str
) -> Remote:
    return fake_store.model_copy(update={"url": hello_repository_lp_url})


def get_command_arguments(
    *,
    name: str = "test-package",
    plane: Plane | None = None,
    path: Path | None = None,
    channel: str = "test/edge",
) -> argparse.Namespace:
    return argparse.Namespace(
        name=name,
        plane=plane,
        path=path,
        channel=channel,
    )


@pytest.mark.usefixtures("fake_dev_token")
def test_clone_all_repositories_available(
    new_tmp_path: Path,
    default_plane: Plane | None,
    clone_command: source_store.CloneCommand,
    craft_publisher_gw_client_mock: MagicMock,
    source_store: services.SourceStoreService,
    fake_origin: Remote,
    fake_upstream: Remote,
    hello_as_store_repository: Remote,
    patched_channel_parser: pytest_mock.MockType,
) -> None:
    """Test if clone works in happy path - all repositories are defined."""
    args = get_command_arguments(channel="ubuntu/jammy", plane=default_plane)
    patched_channel_parser.return_value = args.channel
    craft_publisher_gw_client_mock.get_remotes.return_value = [
        hello_as_store_repository,
        fake_origin,
        fake_upstream,
    ]

    clone_command.run(args)

    repo_path = new_tmp_path / args.name
    assert is_repo(repo_path)

    repo = GitRepo(repo_path)
    assert repo.remote_exists(STORE_REMOTE_NAME)
    # This additionally checks for credentials being removed after initial clone
    assert repo.get_remote_url(STORE_REMOTE_NAME) == hello_as_store_repository.url
    assert repo.get_remote_push_url(STORE_REMOTE_NAME) == NO_PUSH_URL
    assert repo.remote_exists(ORIGIN_REMOTE_NAME)
    assert repo.get_remote_url(ORIGIN_REMOTE_NAME) == fake_origin.url
    assert repo.remote_exists(UPSTREAM_REMOTE_NAME)
    assert repo.get_remote_url(UPSTREAM_REMOTE_NAME) == fake_upstream.url
    assert repo.get_remote_push_url(UPSTREAM_REMOTE_NAME) == NO_PUSH_URL


@pytest.mark.usefixtures("fake_dev_token")
def test_clone_upstream_not_defined(
    new_tmp_path: Path,
    clone_command: source_store.CloneCommand,
    craft_publisher_gw_client_mock: MagicMock,
    fake_origin: Remote,
    hello_as_store_repository: Remote,
    patched_channel_parser: pytest_mock.MockType,
) -> None:
    """Test if clone works if upstream cannot be found."""
    args = get_command_arguments(channel="ubuntu/jammy")
    craft_publisher_gw_client_mock.get_remotes.return_value = [
        hello_as_store_repository,
        fake_origin,
    ]

    patched_channel_parser.return_value = args.channel

    clone_command.run(args)

    repo_path = new_tmp_path / args.name
    assert is_repo(repo_path)

    repo = GitRepo(repo_path)
    assert repo.remote_exists(STORE_REMOTE_NAME)
    assert repo.get_remote_url(STORE_REMOTE_NAME) == hello_as_store_repository.url
    assert repo.get_remote_push_url(STORE_REMOTE_NAME) == NO_PUSH_URL
    assert repo.remote_exists(ORIGIN_REMOTE_NAME)
    assert repo.get_remote_url(ORIGIN_REMOTE_NAME) == fake_origin.url
    assert not repo.remote_exists(UPSTREAM_REMOTE_NAME)


def test_clone_store_repository_does_not_exist(
    new_tmp_path: Path,
    clone_command: source_store.CloneCommand,
    craft_publisher_gw_client_mock: MagicMock,
) -> None:
    """Test if clone errors out if 'store' repository is not found."""
    args = get_command_arguments(channel="ubuntu/jammy")
    craft_publisher_gw_client_mock.get_remotes.return_value = []
    with pytest.raises(errors.StoreRemoteUnavailableError):
        clone_command.run(args)

    repo_path = new_tmp_path / args.name
    assert not is_repo(repo_path)


def test_clone_package_does_not_exist(
    new_tmp_path: Path,
    clone_command: source_store.CloneCommand,
    craft_publisher_gw_client_mock: MagicMock,
) -> None:
    """Test if clone errors out if package is not registered."""
    args = get_command_arguments(channel="ubuntu/jammy")
    craft_publisher_gw_client_mock.get_remotes.side_effect = cs_errors.CraftStoreError(
        "Error 404 returned from store"
    )
    with pytest.raises(cs_errors.CraftStoreError):
        clone_command.run(args)

    repo_path = new_tmp_path / args.name
    assert not is_repo(repo_path)


@pytest.mark.usefixtures("fake_dev_token")
def test_clone_against_different_plane(
    new_tmp_path: Path,
    clone_command: source_store.CloneCommand,
    craft_publisher_gw_client_mock: MagicMock,
    hello_as_store_repository: Remote,
    patched_channel_parser: pytest_mock.MockType,
) -> None:
    """Test if clone can be done against non-standard plane."""
    args = get_command_arguments(
        channel="ubuntu/jammy", plane=Plane.from_str("another/test")
    )
    patched_channel_parser.return_value = args.channel
    get_remotes = craft_publisher_gw_client_mock.get_remotes
    get_remotes.return_value = [hello_as_store_repository]
    clone_command.run(args)

    get_remotes.assert_called_with(
        package_name=args.name,
        plane=args.plane,
        channel=args.channel,
    )
    repo_path = new_tmp_path / args.name
    assert is_repo(repo_path)
    repo = GitRepo(repo_path)
    assert repo.remote_exists(STORE_REMOTE_NAME)
    assert repo.get_remote_url(STORE_REMOTE_NAME) == hello_as_store_repository.url
    assert repo.get_remote_push_url(STORE_REMOTE_NAME) == NO_PUSH_URL
    assert not repo.remote_exists(ORIGIN_REMOTE_NAME)
    assert not repo.remote_exists(UPSTREAM_REMOTE_NAME)


def get_args(
    *, channel: str = "craft/edge", plane: str | None, pkg_name: str = "test-pkg"
) -> list[str]:
    args = ["--channel", channel]
    if plane:
        args.extend(["--plane", plane])
    args.append(pkg_name)
    return args


@pytest.mark.parametrize(
    "plane",
    ["craft/public", "craft/security", "a/b", "ubuntu/test"],
)
def test_parsing_plane_arg(
    clone_command: source_store.CloneCommand,
    plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    clone_command.fill_parser(parser)

    parsed = parser.parse_args(get_args(plane=plane))
    assert isinstance(parsed.plane, source_store.Plane)


@pytest.mark.parametrize(
    "incorrect_plane",
    ["craft", "  ", "ubuntu", "a/b/c"],
)
def test_rejecting_incorrect_plane_arg(
    clone_command: source_store.CloneCommand,
    incorrect_plane: str,
) -> None:
    parser = argparse.ArgumentParser()
    clone_command.fill_parser(parser)

    with pytest.raises(
        errors.IncorrectPlaneSpecifiedError,
        match=f"Incorrect plane {incorrect_plane!r} specified",
    ):
        _ = parser.parse_args(get_args(plane=incorrect_plane))


@pytest.fixture
def project_yaml_filename() -> str:
    return "testcraft.yaml"


@pytest.fixture
def setup_origin_command(app_metadata, fake_services) -> SetupOriginCommand:
    return SetupOriginCommand({"app": app_metadata, "services": fake_services})


@pytest.fixture
def fake_project_directory_without_repository(
    monkeypatch,
    tmp_path,
    fake_project: Project,
    project_path,
    project_yaml_filename: str,
    fake_services,
):
    project_file_path = project_path / project_yaml_filename
    fake_project.to_yaml_file(project_file_path)
    fake_services.get("project").set(fake_project)
    monkeypatch.chdir(project_path)
    return project_path


@pytest.fixture
def fake_project_directory_with_local_git_repository(
    fake_project_directory_without_repository: Path,
):
    repo_path = fake_project_directory_without_repository
    git_repo = GitRepo(repo_path)
    git_repo.add_all()
    git_repo.commit("chore: create init commit")
    return repo_path


@pytest.fixture
def fake_remote_origin() -> str:
    return "https://fake-repository-origin.localhost"


@pytest.fixture
def fake_store_remote_url() -> str:
    return "https://fake-repository-store.localhost"


@pytest.fixture
def fake_project_directory_with_cloned_git_repository(
    fake_project_directory_with_local_git_repository: Path,
    fake_remote_origin: str,
):
    repo_path = fake_project_directory_with_local_git_repository
    git_repo = GitRepo(repo_path)
    git_repo.add_remote("origin", fake_remote_origin)
    return repo_path


def get_setup_origin_command_args(
    *,
    plane: str | None = "test/public",
    create: bool = False,
    external: bool = False,
    requires_pat: bool = False,
) -> argparse.Namespace:
    return argparse.Namespace(
        create=create,
        external=external,
        requires_pat=requires_pat,
        plane=Plane.from_str(plane) if plane else None,
    )


@pytest.mark.usefixtures("fake_project_directory_without_repository")
def test_setup_origin_create_fails(
    setup_origin_command: SetupOriginCommand,
) -> None:
    """Create will be implemented separately, so it should fail now."""
    args = get_setup_origin_command_args(create=True)
    with pytest.raises(NotImplementedError):
        setup_origin_command.run(args)


def test_setup_origin_fails_if_plane_is_incorrect(
    setup_origin_command: SetupOriginCommand,
) -> None:
    incorrect_plane = "@@@"
    arg_parser = argparse.ArgumentParser()
    setup_origin_command.fill_parser(arg_parser)
    with pytest.raises(
        errors.IncorrectPlaneSpecifiedError,
        match=f"Incorrect plane '{incorrect_plane}' specified",
    ):
        arg_parser.parse_args(["--plane", incorrect_plane])


@pytest.mark.usefixtures("fake_project_directory_without_repository")
def test_setup_origin_fails_if_not_a_repository(
    setup_origin_command: SetupOriginCommand,
    fake_project: Project,
) -> None:
    args = get_setup_origin_command_args(external=True)
    with pytest.raises(
        errors.ProjectIsNotRepositoryError,
        match=f"Project '{fake_project.name}' is not a repository",
    ):
        setup_origin_command.run(args)


@pytest.mark.usefixtures("fake_project_directory_with_local_git_repository")
def test_setup_origin_fails_if_repository_is_local(
    setup_origin_command: SetupOriginCommand,
    fake_project: Project,
) -> None:
    args = get_setup_origin_command_args(external=True)
    with pytest.raises(
        errors.RepositoryWithoutOriginError,
        match=f"Project '{fake_project.name}' does not have 'origin' remote.",
    ):
        setup_origin_command.run(args)


@pytest.mark.usefixtures("fake_project_directory_with_cloned_git_repository")
def test_setup_origin_creates_entry_in_the_store(
    setup_origin_command: SetupOriginCommand,
    fake_project: Project,
    fake_remote_origin: str,
    fake_store: Remote,
    craft_publisher_gw_client_mock: Mock,
) -> None:
    args = get_setup_origin_command_args(external=True)
    patched_update_remote = craft_publisher_gw_client_mock.update_remote

    craft_publisher_gw_client_mock.get_remotes.return_value = [fake_store]
    setup_origin_command.run(args)
    patched_update_remote.assert_called_once_with(
        action="setup",
        package_name=fake_project.name,
        remote_name=ORIGIN_REMOTE_NAME,
        remote_type="external",
        access_token=None,
        url=fake_remote_origin,
        plane=args.plane,
    )


@pytest.mark.usefixtures("fake_project_directory_with_cloned_git_repository")
def test_setup_origin_creates_entry_in_the_store_with_pat(
    setup_origin_command: SetupOriginCommand,
    fake_project: Project,
    fake_remote_origin: str,
    fake_store: Remote,
    craft_publisher_gw_client_mock: Mock,
    mocker,
) -> None:
    args = get_setup_origin_command_args(external=True, requires_pat=True)
    patched_update_remote = craft_publisher_gw_client_mock.update_remote

    craft_publisher_gw_client_mock.get_remotes.return_value = [fake_store]

    mocker.patch(
        "craft_application.services.sourcestore.source_store_service.emit.prompt",
        return_value="secret-token",
    )
    setup_origin_command.run(args)
    patched_update_remote.assert_called_once_with(
        action="setup",
        package_name=fake_project.name,
        remote_name=ORIGIN_REMOTE_NAME,
        remote_type="external",
        access_token="secret-token",  # noqa: S106 this is a mock token
        url=fake_remote_origin,
        plane=args.plane,
    )


def test_setup_origin_sets_upstream_if_available(
    setup_origin_command: SetupOriginCommand,
    fake_project_directory_with_cloned_git_repository: Path,
    fake_project: Project,
    fake_remote_origin: str,
    fake_store: Remote,
    craft_publisher_gw_client_mock: Mock,
) -> None:
    upstream_url = "https://some-upstream-url.local"
    git_repo = GitRepo(fake_project_directory_with_cloned_git_repository)
    git_repo.add_remote(UPSTREAM_REMOTE_NAME, upstream_url)
    args = get_setup_origin_command_args(external=True)
    patched_update_remote = craft_publisher_gw_client_mock.update_remote

    craft_publisher_gw_client_mock.get_remotes.return_value = [fake_store]

    setup_origin_command.run(args)
    assert patched_update_remote.mock_calls == [
        call(
            action="setup",
            package_name=fake_project.name,
            remote_name=ORIGIN_REMOTE_NAME,
            remote_type="external",
            access_token=None,
            url=fake_remote_origin,
            plane=args.plane,
        ),
    ]
    assert git_repo.get_remote_push_url(STORE_REMOTE_NAME) == NO_PUSH_URL


def test_setup_origin_sets_store_remote(
    setup_origin_command: SetupOriginCommand,
    fake_project_directory_with_cloned_git_repository: Path,
    fake_project: Project,
    fake_remote_origin: str,
    fake_store: Remote,
    craft_publisher_gw_client_mock: Mock,
) -> None:
    git_repo = GitRepo(fake_project_directory_with_cloned_git_repository)
    args = get_setup_origin_command_args(external=True)
    patched_update_remote = craft_publisher_gw_client_mock.update_remote
    craft_publisher_gw_client_mock.get_remotes.return_value = [fake_store]

    setup_origin_command.run(args)
    patched_update_remote.assert_called_with(
        action="setup",
        package_name=fake_project.name,
        remote_name=ORIGIN_REMOTE_NAME,
        remote_type="external",
        access_token=None,
        url=fake_remote_origin,
        plane=args.plane,
    )
    craft_publisher_gw_client_mock.get_remotes.assert_called_with(
        package_name=fake_project.name,
        plane=args.plane,
        channel=None,
    )

    assert git_repo.get_remote_url(STORE_REMOTE_NAME) == fake_store.url
    assert git_repo.get_remote_push_url(STORE_REMOTE_NAME) == NO_PUSH_URL


def test_setup_origin_sets_store_remote_repository_not_found(
    setup_origin_command: SetupOriginCommand,
    fake_project_directory_with_cloned_git_repository: Path,
    fake_project: Project,
    fake_remote_origin: str,
    craft_publisher_gw_client_mock: Mock,
) -> None:
    git_repo = GitRepo(fake_project_directory_with_cloned_git_repository)
    args = get_setup_origin_command_args(external=True)
    craft_publisher_gw_client_mock.get_remotes.return_value = []
    patched_update_remote = craft_publisher_gw_client_mock.update_remote

    with pytest.raises(errors.StoreRemoteUnavailableError):
        setup_origin_command.run(args)

    patched_update_remote.assert_called_with(
        action="setup",
        package_name=fake_project.name,
        remote_name=ORIGIN_REMOTE_NAME,
        remote_type="external",
        access_token=None,
        url=fake_remote_origin,
        plane=args.plane,
    )
    craft_publisher_gw_client_mock.get_remotes.assert_called_with(
        package_name=fake_project.name,
        plane=args.plane,
        channel=None,
    )

    assert not git_repo.remote_exists(STORE_REMOTE_NAME), (
        f"Remote {STORE_REMOTE_NAME!r} should not be created"
    )


def test_setup_errors_out_if_store_remote_is_already_defined(
    setup_origin_command: SetupOriginCommand,
    fake_project_directory_with_cloned_git_repository: Path,
    fake_project: Project,
    fake_store_remote_url: str,
    craft_publisher_gw_client_mock: Mock,
) -> None:
    store_url = "https://some-other-store.localhost"
    git_repo = GitRepo(fake_project_directory_with_cloned_git_repository)
    git_repo.add_remote(STORE_REMOTE_NAME, store_url)
    args = get_setup_origin_command_args(external=True)
    patched_update_remote = craft_publisher_gw_client_mock.update_remote
    patched_get_remotes = craft_publisher_gw_client_mock.get_remotes

    with pytest.raises(
        errors.StoreRemoteExistsError,
        match=f"Package {fake_project.name!r} has already been setup: "
        f"found {STORE_REMOTE_NAME!r} remote",
    ):
        setup_origin_command.run(args)

    patched_update_remote.assert_not_called()
    patched_get_remotes.assert_not_called()

    # we don't override existing `store` remote
    assert git_repo.get_remote_url(STORE_REMOTE_NAME) == store_url
    assert git_repo.get_remote_push_url(STORE_REMOTE_NAME) is None
