#  This file is part of craft-application.
#
#  Copyright 2026 Canonical Ltd.
#
#  This program is free software: you can redistribute it and/or modify it
#  under the terms of the GNU Lesser General Public License version 3, as
#  published by the Free Software Foundation.
#
#  This program is distributed in the hope that it will be useful, but WITHOUT
#  ANY WARRANTY; without even the implied warranties of MERCHANTABILITY,
#  SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.
#  See the GNU Lesser General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Unit tests for launchpad build models."""

from unittest import mock

import pytest
from craft_application.launchpad.models import Build
from lazr.restfulclient.resource import Entry


@pytest.mark.parametrize("url", ["https://example.com/log.txt.gz", None])
def test_build_log_url(url):
    """A missing build log is None, not the string "None"."""
    obj = mock.Mock(spec=Entry, build_log_url=url)
    obj.resource_type_link = "https://localhost/#snap_build"
    obj.lp_attributes = []
    build = Build(mock.Mock(), obj)

    assert build.build_log_url == url
