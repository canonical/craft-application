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
from craft_application.extensions import Extension, merge_snippet, merge_snippet_into


class _Ext(Extension):
    extension_name = "ext"

    @staticmethod
    def get_supported_bases():
        return ("ubuntu@24.04", "ubuntu@26.04")

    @staticmethod
    def is_experimental(base):
        return False

    def get_root_snippet(self):
        return {"summary": "from ext", "tags": ["a", "b"]}

    def get_part_snippet(self, *, part_name, plugin_name):
        return {"after": [self.get_part_name("part")]} if plugin_name == "nil" else {}

    def get_parts_snippet(self):
        return {self.get_part_name("part"): {"plugin": "nil"}}


def _make(yaml_data, platform=None, cls: type[Extension] = _Ext) -> Extension:
    return cls(
        project_root=pathlib.Path(),
        yaml_data=yaml_data,
        app_name="testcraft",
        platform=platform,
    )


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_attributes(platform):
    extension = _make({"name": "x"}, platform)

    assert extension.platform == platform
    assert extension.extension_name == "ext"
    assert extension.app_name == "testcraft"
    assert extension.yaml_data == {"name": "x"}


@pytest.mark.parametrize(
    "yaml_data", [{}, {"base": "ubuntu@24.04"}, {"base": "ubuntu@26.04"}]
)
def test_get_part_name(yaml_data):
    assert _make(yaml_data).get_part_name("part") == "ext.part"


def test_get_part_name_overridden_separator():
    """Applications can override the separator, for example to keep '/'."""

    class _Slash(_Ext):
        @property
        def _part_name_separator(self):
            return "/"

    extension = _make({}, cls=_Slash)

    assert extension.get_part_name("part") == "ext/part"
    extension.validate()


@pytest.mark.parametrize(
    ("existing", "snippet", "expected"),
    [
        (None, {"a": 1}, {"a": 1}),
        ([], ["a"], ["a"]),
        pytest.param(False, True, False, id="keeps-false"),
        pytest.param(0, 5, 0, id="keeps-zero"),
        pytest.param("", "theirs", "", id="keeps-empty-string"),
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
        "base": "ubuntu@24.04",
        "summary": "mine",
        "tags": ["b", "c"],
        "parts": {"mypart": {"plugin": "nil"}, "other": {"plugin": "dump"}},
    }

    _make(data).apply(data)

    assert data == {
        "base": "ubuntu@24.04",
        "summary": "mine",
        "tags": ["a", "b", "c"],
        "parts": {
            "mypart": {"plugin": "nil", "after": ["ext.part"]},
            "other": {"plugin": "dump"},
            "ext.part": {"plugin": "nil"},
        },
    }


def test_apply_keeps_user_part():
    data = {"base": "ubuntu@24.04", "parts": {"ext.part": {"plugin": "dump"}}}

    _make(data).apply(data)

    assert data["parts"]["ext.part"]["plugin"] == "dump"


def test_merge_snippet_into():
    shared = {"plugin": "nil", "after": ["a"]}
    mapping = {"one": shared, "two": shared}

    merge_snippet_into(mapping, "one", {"after": ["b"], "source": "."})

    assert mapping == {
        "one": {"plugin": "nil", "after": ["b", "a"], "source": "."},
        "two": {"plugin": "nil", "after": ["a"]},
    }
    assert shared == {"plugin": "nil", "after": ["a"]}


def test_apply_shared_part_mapping():
    """Parts sharing one mapping through a YAML alias are merged separately."""
    shared = {"plugin": "nil"}
    data = {"base": "ubuntu@24.04", "parts": {"one": shared, "two": shared}}

    class _OnlyOne(_Ext):
        def get_part_snippet(self, *, part_name, plugin_name):
            return {"after": ["x"]} if part_name == "one" else {}

    _make(data, cls=_OnlyOne).apply(data)

    assert data["parts"]["one"] == {"plugin": "nil", "after": ["x"]}
    assert data["parts"]["two"] == {"plugin": "nil"}
    assert shared == {"plugin": "nil"}


class _Minimal(Extension):
    """The bare minimum extension: it implements only the required methods."""

    extension_name = "minimal"

    @staticmethod
    def get_supported_bases():
        return ()

    @staticmethod
    def is_experimental(base):
        return False


@pytest.mark.parametrize("platform", [None, "amd64"])
def test_minimal_extension(platform):
    data = {"parts": {"p": {"plugin": "nil"}}}
    extension = _make(data, platform, cls=_Minimal)

    extension.validate()
    extension.apply(data)

    assert data == {"parts": {"p": {"plugin": "nil"}}}


@pytest.mark.parametrize("yaml_data", [{}, {"base": "ubuntu@24.04"}])
def test_validate_ok(yaml_data):
    _make(yaml_data).validate()


def test_validate_unsupported_base():
    with pytest.raises(errors.ExtensionError, match="does not support base"):
        _make({"base": "ubuntu@20.04"}).validate()


def test_validate_checks_base_not_build_base():
    """Like Rockcraft, supported bases are checked against ``base``."""
    _make({"base": "ubuntu@24.04", "build-base": "ubuntu@22.04"}).validate()


def test_validate_bare_base():
    class _Bare(_Ext):
        @staticmethod
        def get_supported_bases():
            return ("bare", "ubuntu@24.04")

    _make({"base": "bare", "build-base": "ubuntu@22.04"}, cls=_Bare).validate()


def test_validate_unsupported_bare_base():
    with pytest.raises(errors.ExtensionError, match="'bare'"):
        _make({"base": "bare", "build-base": "ubuntu@24.04"}).validate()


@pytest.mark.parametrize(
    ("yaml_data", "platform", "expected"),
    [
        pytest.param({}, None, None, id="nothing"),
        pytest.param({"base": "ubuntu@24.04"}, None, "ubuntu@24.04", id="base"),
        pytest.param(
            {"base": "bare", "build-base": "ubuntu@24.04"}, None, "bare", id="bare"
        ),
        pytest.param(
            {
                "base": "ubuntu@24.04",
                "platforms": {"p": {"build-for": ["ubuntu@22.04:amd64"]}},
            },
            "p",
            "ubuntu@24.04",
            id="base-wins",
        ),
        pytest.param(
            {"platforms": {"p": {"build-for": ["ubuntu@22.04:amd64"]}}},
            "p",
            "ubuntu@22.04",
            id="build-for",
        ),
        pytest.param(
            {"platforms": {"p": {"build-for": "ubuntu@22.04:amd64"}}},
            "p",
            "ubuntu@22.04",
            id="build-for-str",
        ),
        pytest.param(
            {"platforms": {"ubuntu@26.04:riscv64": None}},
            "ubuntu@26.04:riscv64",
            "ubuntu@26.04",
            id="shorthand",
        ),
        pytest.param({"platforms": {"amd64": None}}, "amd64", None, id="arch-only"),
        pytest.param(
            {"platforms": {"p": {"build-for": ["amd64"]}}}, "p", None, id="no-base"
        ),
        pytest.param(
            {"platforms": {"p": {"build-for": ["ubuntu@22.04:amd64"]}}},
            None,
            None,
            id="no-platform",
        ),
        pytest.param(
            {"platforms": {"p": {"build-for": ["ubuntu@22.04:amd64"]}}},
            "other",
            None,
            id="unknown-platform",
        ),
        pytest.param({"platforms": {"p": {"build-for": []}}}, "p", None, id="empty"),
        pytest.param(
            {"platforms": {"p": {"build-for": ["nope"]}}}, "p", None, id="invalid"
        ),
        pytest.param({"platforms": ["p"]}, "p", None, id="invalid-platforms"),
    ],
)
def test_project_base(yaml_data, platform, expected):
    assert _make(yaml_data, platform).project_base == expected


def test_validate_unsupported_platform_base():
    """Without a ``base``, the platform's base must be supported."""
    data = {"platforms": {"focal": {"build-for": ["ubuntu@20.04:amd64"]}}}

    with pytest.raises(errors.ExtensionError, match="'ubuntu@20.04'"):
        _make(data, "focal").validate()


def test_validate_bad_part_name():
    class _Bad(_Ext):
        def get_parts_snippet(self):
            return {"other/part": {}}

    with pytest.raises(errors.ExtensionError, match="invalid part names"):
        _make({"base": "ubuntu@24.04"}, cls=_Bad).validate()


def test_validate_calls_hook():
    class _Hooked(_Ext):
        def _validate(self):
            raise errors.ExtensionError("hook called")

    with pytest.raises(errors.ExtensionError, match="hook called"):
        _make({}, cls=_Hooked).validate()
