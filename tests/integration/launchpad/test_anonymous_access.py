"""Tests for anonymous access."""

import http

import lazr.restfulclient.errors
import pytest
import requests
from craft_application import launchpad


def _ignore_staging() -> bool:
    """Check if we should ignore staging."""
    # If the base API page is up, run the tests as normal.
    try:
        api_result = requests.get(
            "https://api.staging.launchpad.net/devel/", timeout=4.0
        )
    except requests.RequestException:
        return True
    return api_result.status_code >= http.HTTPStatus.INTERNAL_SERVER_ERROR


_IGNORE_STAGING = _ignore_staging()


@pytest.mark.flaky(reruns=3, reason="Launchpad staging is often unreachable")
@pytest.mark.parametrize(
    "root",
    [
        pytest.param(
            "staging",
            marks=pytest.mark.skipif(
                _IGNORE_STAGING,
                reason="staging endpoint is offline",
            ),
        ),
        "production",
    ],
)
@pytest.mark.slow
def test_anonymous_login(tmp_path, root):
    cache_dir = tmp_path / "cache"
    assert not cache_dir.exists()

    try:
        launchpad.Launchpad.anonymous(
            "craft-application-integration-tests", root=root, cache_dir=cache_dir
        )
    except lazr.restfulclient.errors.HTTPError as exc:
        if exc.response.status >= http.HTTPStatus.INTERNAL_SERVER_ERROR:
            pytest.skip(f"Launchpad returned {exc.response.status}")
        raise

    assert cache_dir.is_dir()


# TODO: Re-enable this
# https://github.com/canonical/craft-application/issues/306
# @pytest.mark.slow
# def test_get_basic_items(anonymous_lp):
#     snapstore_server = anonymous_lp.get_project("snapstore-server")
#     assert snapstore_server.name == "snapstore-server"
#     assert snapstore_server.title == "Snap Store Server"
#
#     snap_recipes = list(models.SnapRecipe.find(anonymous_lp, owner="lengau"))
#     assert len(snap_recipes) > 0
#     for recipe in snap_recipes:
#         assert recipe.owner_name == "lengau"


@pytest.mark.flaky(reruns=3, reason="Launchpad can be flaky")
@pytest.mark.parametrize(
    ("name", "path"),
    [
        ("python-apt", "~deity/python-apt/+git/python-apt"),
        ("charmcraft", "~charmcraft-team/charmcraft/+git/charmcraft"),
    ],
)
@pytest.mark.slow
def test_get_real_repository_by_path(anonymous_lp, name, path):
    try:
        repo = anonymous_lp.get_repository(path=path)
    except lazr.restfulclient.errors.HTTPError as exc:
        if exc.response.status >= http.HTTPStatus.INTERNAL_SERVER_ERROR:
            pytest.skip(f"Launchpad returned {exc.response.status}")
        raise

    assert repo.git_https_url.endswith(name)
    assert repo.name == name


@pytest.mark.flaky(reruns=3, reason="Launchpad can be flaky")
@pytest.mark.parametrize(
    ("name", "owner", "project"),
    [
        ("python-apt", "deity", "python-apt"),
        ("charmcraft", "charmcraft-team", "charmcraft"),
        ("snapcraft", "canonical-starcraft", "snapcraft"),
    ],
)
@pytest.mark.slow
def test_get_real_repository_by_name(anonymous_lp, name, owner, project):
    try:
        repo = anonymous_lp.get_repository(name=name, owner=owner, project=project)
    except lazr.restfulclient.errors.HTTPError as exc:
        if exc.response.status >= http.HTTPStatus.INTERNAL_SERVER_ERROR:
            pytest.skip(f"Launchpad returned {exc.response.status}")
        raise

    assert repo.name == name
    assert repo.owner_name == owner
