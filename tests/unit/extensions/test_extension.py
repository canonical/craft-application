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
# SATISFACTORY QUALITY, or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License along
# with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Tests for the extension base class."""

import pathlib

import pytest
from craft_application import errors
from craft_application.extensions import Extension, merge_snippet


class _Ext(Extension):
    name = "ext"

    @staticmethod
    def get_supported_bases():
        return ("ubuntu@24.04",)

    @staticmethod
    def is_experimental(base):
        return False

    def get_root_snippet(self):
        return {"summary": "from ext", "tags": ["a", "b"]}

    def get_part_snippet(self, *, part_name, plugin_name):
        return {"after": ["ext/part"]} if plugin_name == "nil" else {}

    def get_parts_snippet(self):
        return {"ext/part": {"plugin": "nil"}}


def _make(yaml_data, platform=None) -> _Ext:
    return _Ext(
        project_root=pathlib.Path(),
        yaml_data=yaml_data,
        app_name="testcraft",
        platform=platform,
    )


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_platform(platform):
    assert _make({}, platform).platform == platform


@pytest.mark.parametrize(
    ("existing", "snippet", "expected"),
    [
        (None, {"a": 1}, {"a": 1}),
        ("mine", "theirs", "mine"),
        (["b", "c"], ["a", "b"], ["a", "b", "c"]),
        ([{"x": 1}], [{"y": 2}], [{"y": 2}, {"x": 1}]),
        (
            {"a": {"b": 1}},
            {"a": {"b": 2, "c": 3}, "d": 4},
            {"a": {"b": 1, "c": 3}, "d": 4},
        ),
    ],
)
def test_merge_snippet(existing, snippet, expected):
    assert merge_snippet(existing, snippet) == expected


def test_merge_snippet_does_not_alias():
    snippet = {"a": [1]}
    merged = merge_snippet(None, snippet)
    merged["a"].append(2)
    assert snippet == {"a": [1]}


def test_apply():
    data = {
        "summary": "mine",
        "tags": ["b", "c"],
        "parts": {"mypart": {"plugin": "nil"}, "other": {"plugin": "dump"}},
    }

    _make(data).apply(data)

    assert data == {
        "summary": "mine",
        "tags": ["a", "b", "c"],
        "parts": {
            "mypart": {"plugin": "nil", "after": ["ext/part"]},
            "other": {"plugin": "dump"},
            "ext/part": {"plugin": "nil"},
        },
    }


def test_validate_ok():
    _make({"base": "ubuntu@24.04"}).validate()


def test_validate_unsupported_base():
    with pytest.raises(errors.ExtensionError, match="does not support base"):
        _make({"base": "ubuntu@20.04"}).validate()


def test_validate_bad_part_name():
    class _Bad(_Ext):
        def get_parts_snippet(self):
            return {"other/part": {}}

    with pytest.raises(errors.ExtensionError, match="invalid part names"):
        _Bad(project_root=pathlib.Path(), yaml_data={}, app_name="x").validate()
