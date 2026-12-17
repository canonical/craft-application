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
"""Utilities to interact with pkgproxy.

pkgproxy (https://gitlab.com/zygoon/pkgproxy, docs at
https://zygoon.pl/pkgproxy/) is a systemwide package caching proxy. The
integration works by asking pkgproxy's ``pkgproxyctl`` tool, or the
pkgproxy's own setup page for a remote proxy, to point the build
environment's LXD project at the proxy, in the same way a user would set
it up by hand with ``pkgproxyctl setup lxd -project <project>``.
"""

import contextlib
import http.client
import json
import pathlib
import re
import shutil
import socket
import subprocess
import urllib.request

import snaphelpers
from craft_cli import CraftError, EmitterMode, emit

#: Default address pkgproxy listens on.
DEFAULT_ADDR = "localhost:3142"

#: Fallback timeout, in seconds, for talking to the pkgproxy API.
API_TIMEOUT = 5.0

# Candidate locations of the read-only stats API socket, in probe order.
_STATS_SOCKETS = (
    pathlib.Path("/var/snap/pkgproxy/common/stats.sock"),
    pathlib.Path("/run/pkgproxy/stats.sock"),
)

#: Profile config key set on the LXD project's default profile while the
#: setup was applied by craft-application. Only a profile carrying it is
#: undone when the pkgproxy configuration is later removed.
SETUP_MARKER = "user.craft-pkgproxy"


class _UnixSocketConnection(http.client.HTTPConnection):
    """HTTP connection over a UNIX socket, for the pkgproxy stats API."""

    def __init__(self, socket_path: pathlib.Path) -> None:
        super().__init__("localhost", timeout=API_TIMEOUT)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(str(self._socket_path))
        self.sock = sock


class PkgProxyError(CraftError):
    """Errors related to the pkgproxy integration."""


#: HTTP status for a successful pkgproxy API call.
_HTTP_OK = 200


def _request_json(conn: http.client.HTTPConnection, path: str) -> dict:
    """GET ``path`` on ``conn`` and parse the JSON response.

    :raises OSError: If the connection to pkgproxy fails.
    :raises PkgProxyError: On HTTP errors or invalid JSON.
    """
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read()
    if response.status != _HTTP_OK:
        raise PkgProxyError(
            f"pkgproxy API at {path!r} returned HTTP {response.status}",
        )
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise PkgProxyError(f"pkgproxy API returned invalid JSON: {exc}") from exc


def check_local_daemon() -> dict:
    """Ask the local pkgproxy daemon for its info over the stats socket.

    :returns: The parsed ``/pkgproxy/v1/info`` document.
    :raises PkgProxyError: If pkgproxy is not reachable on any of the known
      stats socket locations.
    """
    last_error: Exception | None = None
    for socket_path in _STATS_SOCKETS:
        if not socket_path.exists():
            continue
        conn = _UnixSocketConnection(socket_path)
        try:
            info = _request_json(conn, "/pkgproxy/v1/info")
        except OSError as exc:
            # Cannot connect to this socket; try the next candidate location.
            last_error = exc
            conn.close()
        else:
            conn.close()
            return info

    raise PkgProxyError(
        "pkgproxy is not reachable on this machine",
        details=(
            "Probed the stats API sockets: "
            + ", ".join(str(path) for path in _STATS_SOCKETS)
            + f". Last error: {last_error}"
        ),
    )


def check_remote_daemon(addr: str) -> dict:
    """Check that pkgproxy is reachable at ``addr`` over the network.

    :param addr: The pkgproxy address as ``host:port``.
    :returns: The parsed ``/pkgproxy/v1/health`` document.
    :raises PkgProxyError: If pkgproxy is not reachable at ``addr``.
    """
    host, _, port = addr.rpartition(":")
    if not host or not port.isdigit():
        raise PkgProxyError(
            f"invalid pkgproxy address {addr!r}",
            details="The address must be in 'host:port' form, e.g. '10.0.0.1:3142'.",
        )
    conn = http.client.HTTPConnection(host, int(port), timeout=API_TIMEOUT)
    try:
        return _request_json(conn, "/pkgproxy/v1/health")
    except OSError as exc:
        raise PkgProxyError(
            f"cannot reach pkgproxy at {addr!r}",
            details="Check that pkgproxy is running and reachable at this address.",
        ) from exc
    finally:
        conn.close()


def verify_installed() -> None:
    """Verify that pkgproxy's pkgproxyctl tool is installed.

    :raises PkgProxyError: If pkgproxyctl is not found on the path.
    """
    if (
        shutil.which("pkgproxyctl") is None
        and shutil.which("pkgproxy.pkgproxyctl") is None
    ):
        raise PkgProxyError(
            "pkgproxy is not installed",
            details="Install it with: sudo snap install pkgproxy",
        )


#: The path on the pkgproxy setup page that serves the LXD setup script.
_SETUP_PAGE_LXD_PATH = "/setup/lxd"


def setup_tool(*, project: str, addr: str | None = None) -> None:
    """Point a LXD project's build environments at pkgproxy.

    This runs the same commands a user would run to set up the tool by hand,
    applied by piping their output through ``sh``:

    - With pkgproxy installed locally, ``pkgproxyctl setup lxd -project
      <project>``.
    - Otherwise, for a remote pkgproxy at ``addr``, the equivalent setup
      script from pkgproxy's setup page at ``http://<addr>/setup/lxd``, with
      the project it targets rewritten. The script travels over plain HTTP
      in either case; piping it to ``sh`` trusts the network to the pkgproxy
      the same way using the proxy does.

    The script patches the project's default profile and removes stale base
    instances, so the next launch uses pkgproxy.

    :param project: The name of the LXD project used by the app.
    :param addr: The pkgproxy address as ``host:port``. If None, the local
      daemon's defaults are used.
    """
    if addr:
        command = _fetch_setup_script(addr, project=project)
        emit.debug(
            f"Applying pkgproxy setup: setup page at {addr}, project {project!r}"
        )
        _run_setup_script(
            command, error=f"pkgproxy setup for LXD project {project!r} failed"
        )
        return

    verify_installed()
    command = f"pkgproxyctl setup lxd -project {project}"
    emit.debug(f"Applying pkgproxy setup: {command} | sh")
    _run_setup_script(
        None,
        shell_command=f"{command} | sh",
        error=f"pkgproxy setup for LXD project {project!r} failed",
    )
    # The setup deletes stale base instances; craft-providers recreates them
    # with the patched profile on the next launch.


def _fetch_setup_script(addr: str, *, project: str, undo: bool = False) -> str:
    """Fetch the LXD setup (or undo) script from a pkgproxy setup page.

    The script targets the project named by pkgproxyctl; rewrite the
    ``project='...'`` assignment so it targets the app's LXD project.
    """
    url = f"http://{addr}{_SETUP_PAGE_LXD_PATH}{'?undo=1' if undo else ''}"
    try:
        with urllib.request.urlopen(url, timeout=API_TIMEOUT) as response:
            script = response.read().decode()
    except OSError as exc:
        raise PkgProxyError(
            f"cannot fetch the pkgproxy setup page at {url!r}",
            details=str(exc),
        ) from exc
    rewritten, count = re.subn(
        r"project='[^']*'", f"project='{project}'", script, count=1
    )
    if count != 1:
        raise PkgProxyError(
            "unexpected pkgproxy setup page response",
            details=f"The script at {url!r} does not name a project.",
        )
    return rewritten


def _run_setup_script(
    script: str | None,
    *,
    shell_command: str | None = None,
    error: str,
) -> None:
    """Pipe a pkgproxy setup (or undo) script through ``sh``.

    Either pass the script text (piped on stdin) or a ``shell_command`` to
    run through ``sh -c`` (e.g. ``pkgproxyctl ... | sh``).
    """
    command: list[str] = ["sh"]
    if shell_command:
        command.extend(["-c", shell_command])
    try:
        subprocess.run(command, input=script, check=True, text=True)
    except subprocess.CalledProcessError as exc:
        raise PkgProxyError(
            error,
            details="Run the setup script by hand for more details.",
        ) from exc


def _apply_setup(*, project: str, setting: bool | str) -> None:
    """Apply the pkgproxy setup for a LXD project, unless already applied."""
    # Re-running the setup deletes base instances, so skip it when it was
    # already applied by a previous run.
    if has_setup_marker(project=project):
        emit.debug("pkgproxy setup already applied to this LXD project.")
        return

    addr: str | None = None
    marker_value = "local"
    if isinstance(setting, str):
        addr = setting
        marker_value = setting
        info = check_remote_daemon(addr)
    else:
        info = check_local_daemon()
    emit.progress(f"Using {format_daemon_info(info)}")

    setup_tool(project=project, addr=addr)
    set_setup_marker(project=project, value=marker_value)


def _undo_setup(*, project: str) -> None:
    """Undo a setup previously applied by craft-application, best-effort.

    Setups applied by the user by hand are left alone. Failures are reported
    but do not propagate: a build or configuration change must not be broken
    by leftover proxy configuration that can no longer be removed. The setup
    marker is kept, so the next attempt retries the undo.
    """
    try:
        marker = get_setup_marker(project=project)
        if marker is None:
            return
        emit.progress("Undoing the pkgproxy setup of the build environment.")
        undo_tool(project=project, addr=None if marker == "local" else marker)
        clear_setup_marker(project=project)
    except (PkgProxyError, OSError) as exc:
        emit.progress(f"Warning: could not undo the pkgproxy setup: {exc}")


def sync_setup(*, project: str, setting: bool | str | None) -> None:
    """Sync the pkgproxy setup of a LXD project with a configuration value.

    With a truthy ``setting``, the project is pointed at pkgproxy (local
    daemon for ``True``, the given ``host:port`` for a string). Otherwise, a
    setup previously applied by craft-application is undone.
    """
    if setting:
        _apply_setup(project=project, setting=setting)
    else:
        _undo_setup(project=project)


def configure_hook(*, app_name: str) -> None:
    """Sync the pkgproxy setup with the snap configuration.

    This is the entry point for an application's ``configure`` hook: it
    applies the pkgproxy setup when the ``pkgproxy`` configuration item is
    set and undoes it when the item is removed, so that ``snap set`` and
    ``snap unset`` alone change the build environment configuration. The
    pkgproxy integration only applies to LXD builds.
    """
    with contextlib.suppress(RuntimeError):
        emit.init(EmitterMode.BRIEF, app_name, f"Configuring {app_name}")

    if not snaphelpers.is_snap():
        return
    try:
        options = snaphelpers.SnapConfigOptions(keys=["pkgproxy"])
        options.fetch()
    except (AttributeError, snaphelpers.SnapCtlError) as error:
        emit.progress(f"Warning: could not read the snap configuration: {error!r}")
        return

    setting = options.as_dict().get("pkgproxy") or False
    if not isinstance(setting, (bool, str)):
        setting = str(setting)
    sync_setup(project=app_name, setting=setting)


def format_daemon_info(info: dict) -> str:
    """Format the info document from the pkgproxy API for user display."""
    version = info.get("version", "unknown version")
    addr = info.get("addr", DEFAULT_ADDR)
    offline = info.get("offline", {}).get("mode", "never")
    return f"pkgproxy {version} at {addr} (offline mode: {offline})"


def _lxc_query(action: str, data: str | None, project: str) -> str:
    """Send an HTTP request to the local LXD API through ``lxc query``."""
    command = ["lxc", "query", "-X", action]
    if data is not None:
        command.extend(["-d", data])
    command.append(f"local:/1.0/profiles/default?project={project}")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise PkgProxyError(
            f"cannot update LXD project {project!r}",
            details=result.stderr.strip() or f"Command: {' '.join(command)}",
        )
    return result.stdout


def get_setup_marker(*, project: str) -> str | None:
    """Get the craft setup marker value from a LXD project's profile.

    The marker value names the pkgproxy the setup applied: ``local`` for
    the local daemon, or a ``host:port`` address for a remote one. Older
    craft-application versions stored just ``true``; treat that as local.

    :returns: The marker value, or None when the profile carries no marker.
      A project that does not exist yet (e.g. before the first build) has
      no marker.

    :raises PkgProxyError: If LXD cannot be queried.
    """
    command = [
        "lxc",
        "query",
        "-X",
        "GET",
        f"local:/1.0/profiles/default?project={project}",
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        if "not found" in result.stderr.lower():
            return None
        raise PkgProxyError(
            f"cannot query LXD project {project!r}",
            details=result.stderr.strip() or f"Command: {' '.join(command)}",
        )
    try:
        config = json.loads(result.stdout).get("config", {})
    except json.JSONDecodeError as exc:
        raise PkgProxyError(f"invalid LXD API response: {exc}") from exc
    value = config.get(SETUP_MARKER)
    if value in (None, "", "true"):
        return "local" if value else None
    return str(value)


def has_setup_marker(*, project: str) -> bool:
    """Whether ``project``'s default profile carries the craft setup marker."""
    return get_setup_marker(project=project) is not None


def set_setup_marker(*, project: str, value: str = "local") -> None:
    """Mark the project as set up by craft-application.

    :param value: The pkgproxy the setup applied: ``local``, or a
      ``host:port`` address.
    """
    _lxc_query("PATCH", json.dumps({"config": {SETUP_MARKER: value}}), project)


def clear_setup_marker(*, project: str) -> None:
    """Remove the craft setup marker from the project."""
    _lxc_query("PATCH", json.dumps({"config": {SETUP_MARKER: ""}}), project)


def undo_tool(*, project: str, addr: str | None = None) -> None:
    """Undo the pkgproxy setup for a LXD project.

    This runs the undo commands a user would run by hand, the counterpart
    of :func:`setup_tool`:

    - With pkgproxy installed locally, ``pkgproxyctl setup lxd -undo
      -project <project>``.
    - Otherwise, for a remote pkgproxy at ``addr``, the undo script from
      the setup page at ``http://<addr>/setup/lxd``.

    :param project: The name of the LXD project used by the app.
    :param addr: The pkgproxy address as ``host:port``. If None, the local
      daemon's defaults are used.
    """
    error = f"pkgproxy setup undo for LXD project {project!r} failed"
    if addr:
        script = _fetch_setup_script(addr, project=project, undo=True)
        emit.debug(f"Undoing pkgproxy setup: setup page at {addr}, project {project!r}")
        _run_setup_script(script, error=error)
        return

    verify_installed()
    command = f"pkgproxyctl setup lxd -undo -project {project}"
    emit.debug(f"Undoing pkgproxy setup: {command} | sh")
    _run_setup_script(None, shell_command=f"{command} | sh", error=error)
