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
# SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Unit tests for pkgproxy utilities."""

import http.client
import json
import subprocess
from unittest import mock

import pytest
from craft_application import pkgproxy


@pytest.fixture
def fake_stats_socket(tmp_path, monkeypatch):
    """Point the stats socket probe at a socket path that exists."""
    socket_path = tmp_path / "stats.sock"
    socket_path.touch()
    monkeypatch.setattr(pkgproxy, "_STATS_SOCKETS", (socket_path,))
    return socket_path


def test_check_local_daemon_unreachable(fake_stats_socket):
    with pytest.raises(pkgproxy.PkgProxyError, match="pkgproxy is not reachable"):
        pkgproxy.check_local_daemon()


def _fake_connection(response: mock.MagicMock) -> mock.MagicMock:
    connection = mock.MagicMock()
    connection.getresponse.return_value = response
    return connection


def test_check_local_daemon(monkeypatch, fake_stats_socket):
    info = {"addr": ":3142", "version": "v0.13.0"}
    response = mock.MagicMock(status=200)
    response.read.return_value = json.dumps(info).encode()
    connection = _fake_connection(response)
    monkeypatch.setattr(
        pkgproxy, "_UnixSocketConnection", mock.Mock(return_value=connection)
    )

    assert pkgproxy.check_local_daemon() == info


def test_check_local_daemon_bad_status(monkeypatch, fake_stats_socket):
    response = mock.MagicMock(status=503)
    connection = _fake_connection(response)
    monkeypatch.setattr(
        pkgproxy, "_UnixSocketConnection", mock.Mock(return_value=connection)
    )

    with pytest.raises(pkgproxy.PkgProxyError, match="HTTP 503"):
        pkgproxy.check_local_daemon()


def test_check_remote_daemon_invalid_addr():
    with pytest.raises(pkgproxy.PkgProxyError, match="invalid pkgproxy address"):
        pkgproxy.check_remote_daemon("not-an-address")


def test_check_remote_daemon(monkeypatch):
    health = {"status": "ok", "mode": "never"}
    response = mock.MagicMock(status=200)
    response.read.return_value = json.dumps(health).encode()
    connection = _fake_connection(response)
    mock_http = mock.Mock(return_value=connection)
    monkeypatch.setattr(http.client, "HTTPConnection", mock_http)

    assert pkgproxy.check_remote_daemon("10.0.0.1:3142") == health
    assert mock_http.call_args == mock.call(
        "10.0.0.1", 3142, timeout=pkgproxy.API_TIMEOUT
    )


def test_verify_installed(monkeypatch):
    monkeypatch.setattr(pkgproxy.shutil, "which", lambda name: "/usr/bin/pkgproxyctl")
    pkgproxy.verify_installed()


def test_verify_installed_missing(monkeypatch):
    monkeypatch.setattr(pkgproxy.shutil, "which", lambda name: None)
    with pytest.raises(pkgproxy.PkgProxyError, match="pkgproxy is not installed"):
        pkgproxy.verify_installed()


def test_setup_tool(mocker):
    mocker.patch.object(pkgproxy, "verify_installed")
    run = mocker.patch("subprocess.run")

    pkgproxy.setup_tool(project="testcraft")

    assert run.call_args == mock.call(
        ["sh", "-c", "pkgproxyctl setup lxd -project testcraft | sh"], check=True
    )


def test_setup_tool_addr(mocker):
    mocker.patch.object(pkgproxy, "verify_installed")
    run = mocker.patch("subprocess.run")

    pkgproxy.setup_tool(project="testcraft", addr="10.0.0.1:3142")

    assert run.call_args == mock.call(
        [
            "sh",
            "-c",
            "pkgproxyctl setup lxd -project testcraft -addr 10.0.0.1:3142 | sh",
        ],
        check=True,
    )


def test_setup_tool_failure(mocker):
    mocker.patch.object(pkgproxy, "verify_installed")
    mocker.patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(1, "pkgproxyctl"),
    )

    with pytest.raises(pkgproxy.PkgProxyError, match="pkgproxy setup .* failed"):
        pkgproxy.setup_tool(project="testcraft")


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        ({}, "pkgproxy unknown version at localhost:3142 (offline mode: never)"),
        (
            {"version": "v0.13.0", "addr": ":3142"},
            "pkgproxy v0.13.0 at :3142 (offline mode: never)",
        ),
        (
            {"version": "v0.13.0", "addr": ":3142", "offline": {"mode": "offline"}},
            "pkgproxy v0.13.0 at :3142 (offline mode: offline)",
        ),
    ],
)
def test_format_daemon_info(info, expected):
    assert pkgproxy.format_daemon_info(info) == expected


def test_has_setup_marker(monkeypatch):
    profile = {"config": {pkgproxy.SETUP_MARKER: "true", "other": "x"}}
    run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=json.dumps(profile)))
    monkeypatch.setattr(subprocess, "run", run)

    assert pkgproxy.has_setup_marker(project="testcraft") is True
    command = run.call_args[0][0]
    assert command[:2] == ["lxc", "query"]
    assert command[-1] == "local:/1.0/profiles/default?project=testcraft"


def test_has_setup_marker_absent(monkeypatch):
    profile = {"config": {"other": "x"}}
    run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=json.dumps(profile)))
    monkeypatch.setattr(subprocess, "run", run)

    assert pkgproxy.has_setup_marker(project="testcraft") is False


def test_has_setup_marker_error(monkeypatch):
    run = mock.Mock(return_value=mock.Mock(returncode=1, stdout="", stderr="boom"))
    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(pkgproxy.PkgProxyError, match="cannot query LXD project"):
        pkgproxy.has_setup_marker(project="testcraft")


def test_has_setup_marker_missing_project(monkeypatch):
    """A project that does not exist yet has no marker."""
    run = mock.Mock(
        return_value=mock.Mock(returncode=1, stdout="", stderr="Project not found")
    )
    monkeypatch.setattr(subprocess, "run", run)

    assert pkgproxy.has_setup_marker(project="testcraft") is False


def test_set_and_clear_setup_marker(monkeypatch):
    run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=""))
    monkeypatch.setattr(subprocess, "run", run)

    pkgproxy.set_setup_marker(project="testcraft")
    set_data = run.call_args[0][0][run.call_args[0][0].index("-d") + 1]
    assert pkgproxy.SETUP_MARKER in set_data

    pkgproxy.clear_setup_marker(project="testcraft")
    clear_data = run.call_args[0][0][run.call_args[0][0].index("-d") + 1]
    assert json.loads(clear_data) == {"config": {pkgproxy.SETUP_MARKER: ""}}


def test_undo_tool(mocker):
    mocker.patch.object(pkgproxy, "verify_installed")
    run = mocker.patch("subprocess.run")

    pkgproxy.undo_tool(project="testcraft")

    assert run.call_args == mock.call(
        ["sh", "-c", "pkgproxyctl setup lxd -undo -project testcraft | sh"],
        check=True,
    )


def test_undo_tool_failure(mocker):
    mocker.patch.object(pkgproxy, "verify_installed")
    mocker.patch(
        "subprocess.run",
        side_effect=subprocess.CalledProcessError(1, "pkgproxyctl"),
    )

    with pytest.raises(pkgproxy.PkgProxyError, match="undo.* failed"):
        pkgproxy.undo_tool(project="testcraft")


class _FakeSnapConfigOptions:
    """Fake snaphelpers.SnapConfigOptions returning canned values."""

    data: dict = {}

    def __init__(self, keys):
        pass

    def fetch(self):
        pass

    def as_dict(self):
        return dict(self.data)


@pytest.fixture
def mock_sync(mocker):
    """Mock out the pkgproxy setup primitives used by sync_setup()."""
    return mock.MagicMock(
        has_setup_marker=mocker.patch.object(
            pkgproxy, "has_setup_marker", return_value=False
        ),
        check_local_daemon=mocker.patch.object(
            pkgproxy, "check_local_daemon", return_value={}
        ),
        check_remote_daemon=mocker.patch.object(
            pkgproxy, "check_remote_daemon", return_value={}
        ),
        setup_tool=mocker.patch.object(pkgproxy, "setup_tool"),
        set_setup_marker=mocker.patch.object(pkgproxy, "set_setup_marker"),
        undo_tool=mocker.patch.object(pkgproxy, "undo_tool"),
        clear_setup_marker=mocker.patch.object(pkgproxy, "clear_setup_marker"),
    )


def test_sync_setup_applies(mock_sync):
    pkgproxy.sync_setup(project="testcraft", setting=True)

    mock_sync.check_local_daemon.assert_called_once_with()
    mock_sync.setup_tool.assert_called_once_with(project="testcraft", addr=None)
    mock_sync.set_setup_marker.assert_called_once_with(project="testcraft")


def test_sync_setup_applies_addr(mock_sync):
    pkgproxy.sync_setup(project="testcraft", setting="10.0.0.1:3142")

    mock_sync.check_remote_daemon.assert_called_once_with("10.0.0.1:3142")
    mock_sync.check_local_daemon.assert_not_called()


def test_sync_setup_skips_applied(mock_sync):
    mock_sync.has_setup_marker.return_value = True

    pkgproxy.sync_setup(project="testcraft", setting=True)

    mock_sync.check_local_daemon.assert_not_called()
    mock_sync.setup_tool.assert_not_called()


def test_sync_setup_undoes(mock_sync):
    mock_sync.has_setup_marker.return_value = True

    pkgproxy.sync_setup(project="testcraft", setting=None)

    mock_sync.undo_tool.assert_called_once_with(project="testcraft")
    mock_sync.clear_setup_marker.assert_called_once_with(project="testcraft")


def test_sync_setup_undo_error_is_best_effort(mock_sync):
    mock_sync.has_setup_marker.return_value = True
    mock_sync.undo_tool.side_effect = pkgproxy.PkgProxyError("boom")

    pkgproxy.sync_setup(project="testcraft", setting=False)

    mock_sync.clear_setup_marker.assert_not_called()


def test_configure_hook_not_snap(mocker, mock_sync):
    mocker.patch.object(pkgproxy.snaphelpers, "is_snap", return_value=False)

    pkgproxy.configure_hook(app_name="testcraft")

    mock_sync.setup_tool.assert_not_called()
    mock_sync.undo_tool.assert_not_called()


@pytest.mark.parametrize(
    ("config_data", "expected_undo"),
    [
        ({"pkgproxy": True}, False),
        ({"pkgproxy": "10.0.0.1:3142"}, False),
        ({}, True),
        ({"pkgproxy": False}, True),
    ],
)
def test_configure_hook(mocker, mock_sync, config_data, expected_undo):
    mocker.patch.object(pkgproxy.snaphelpers, "is_snap", return_value=True)
    mocker.patch.object(
        pkgproxy.snaphelpers, "SnapConfigOptions", _FakeSnapConfigOptions
    )
    _FakeSnapConfigOptions.data = config_data
    # For undo cases the marker is present; for apply cases it is not.
    mock_sync.has_setup_marker.return_value = expected_undo

    pkgproxy.configure_hook(app_name="testcraft")

    assert mock_sync.undo_tool.called is expected_undo
    assert mock_sync.setup_tool.called is not expected_undo
