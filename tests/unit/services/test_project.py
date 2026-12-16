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
"""Unit tests for the ProjectService."""

import copy
import dataclasses
import datetime as dt
import pathlib
import re
import textwrap
from typing import Any, cast
from unittest import mock

import craft_platforms
import freezegun
import pytest
import pytest_mock
from craft_application import _const, errors, models, util
from craft_application.application import AppMetadata
from craft_application.errors import CraftValidationError
from craft_application.services.project import ProjectService
from craft_application.services.service_factory import ServiceFactory
from craft_parts import ProjectVar, ProjectVarInfo
from distro_support.errors import UnknownDistributionError, UnknownVersionError
from hypothesis import given, strategies


@pytest.fixture
def real_project_service(fake_services: ServiceFactory):
    fake_services.register("project", ProjectService)
    del fake_services._services["project"]
    svc = fake_services.get("project")
    assert type(svc) is ProjectService
    return svc


@pytest.mark.parametrize(
    "invalid_platforms",
    [
        pytest.param(["amd64", "arm64"], id="list-of-platforms"),
        pytest.param([], id="empty-list"),
        pytest.param("amd64", id="string"),
    ],
)
def test_get_platforms_rejects_non_mapping(
    real_project_service: ProjectService, invalid_platforms: Any
):
    real_project_service._load_raw_project = lambda: {"platforms": invalid_platforms}

    with pytest.raises(CraftValidationError):
        real_project_service.get_platforms()


@pytest.mark.parametrize(
    ("platforms_dict", "platform"),
    [
        *(
            pytest.param({arch: None}, None, id=arch)
            for arch in craft_platforms.DebianArchitecture
        ),
        pytest.param(
            {"platform-independent": {"build-on": ["s390x"], "build-for": ["all"]}},
            None,
            id="platform-independent",
        ),
        *(
            pytest.param(
                {
                    "noble": {
                        "build-on": ["ubuntu@24.04:riscv64"],
                        "build-for": ["ubuntu@24.04:riscv64"],
                    },
                    "jammy": {
                        "build-on": ["ubuntu@22.04:amd64"],
                        "build-for": ["ubuntu@22.04:amd64"],
                    },
                },
                platform,
                id=f"multi-base-{platform}",
            )
            for platform in [None, "noble", "jammy"]
        ),
        *(
            pytest.param(
                {"amd64": {"build-on": ["amd64", "arm64", "riscv64", "s390x"]}},
                "amd64",
                id=f"implicit-build-for-{platform}",
            )
            for platform in [None, "amd64"]
        ),
    ],
)
def test_configure_success_self_select(
    real_project_service: ProjectService,
    fake_host_architecture: craft_platforms.DebianArchitecture,
    platforms_dict: dict[str, Any],
    platform: str | None,
):
    real_project_service._load_raw_project = lambda: {"platforms": platforms_dict}

    real_project_service.configure(platform=platform, build_for=None)


def test_resolve_file_path_success(
    real_project_service: ProjectService,
    project_path: pathlib.Path,
    app_metadata: AppMetadata,
):
    project_file = project_path / f"{app_metadata.name}.yaml"
    project_file.touch()

    assert real_project_service.resolve_project_file_path() == project_file


def test_resolve_file_path_missing(
    real_project_service: ProjectService, project_path: pathlib.Path
):
    with pytest.raises(
        errors.ProjectFileMissingError,
        match=rf"Project file '[a-z]+.yaml' not found in '{project_path}'.",
    ):
        real_project_service.resolve_project_file_path()


@pytest.mark.parametrize(
    ("project_yaml", "expected"),
    [
        pytest.param("{}", {}, id="empty-dict"),
        pytest.param("name: thing!", {"name": "thing!"}, id="name-only"),
    ],
)
def test_load_raw_project(
    real_project_service: ProjectService, project_path, project_yaml, expected
):
    (project_path / "testcraft.yaml").write_text(project_yaml)

    assert real_project_service._load_raw_project() == expected


@pytest.mark.parametrize(
    ("invalid_yaml", "details"),
    [
        ("", "Project file should be a YAML mapping, not 'NoneType'"),
        ("'Hello'", "Project file should be a YAML mapping, not 'str'"),
    ],
)
def test_load_raw_project_invalid(
    real_project_service: ProjectService, project_path, invalid_yaml, details
):
    (project_path / "testcraft.yaml").write_text(invalid_yaml)

    with pytest.raises(
        errors.ProjectFileInvalidError, match="^Invalid project file.$"
    ) as exc_info:
        real_project_service._load_raw_project()

    assert exc_info.value.details == details


@pytest.mark.parametrize(
    ("platforms", "expected"),
    [
        pytest.param({}, {}, id="empty"),
        *(
            pytest.param(
                {str(arch): None},
                {str(arch): {"build-on": [str(arch)], "build-for": [str(arch)]}},
                id=f"expand-{arch}",
            )
            for arch in craft_platforms.DebianArchitecture
        ),
        *(
            pytest.param(
                {"anything": {"build-on": [str(arch)], "build-for": ["all"]}},
                {"anything": {"build-on": [str(arch)], "build-for": ["all"]}},
                id=f"on-{arch}-for-all",
            )
            for arch in craft_platforms.DebianArchitecture
        ),
        *(
            pytest.param(
                {"unvectored": {"build-on": str(arch), "build-for": "all"}},
                {"unvectored": {"build-on": [str(arch)], "build-for": ["all"]}},
                id=f"vectorise-{arch}",
            )
            for arch in craft_platforms.DebianArchitecture
        ),
        pytest.param(
            {"s390x": {"build-on": ["amd64", "arm64", "riscv64", "s390x"]}},
            {
                "s390x": {
                    "build-on": ["amd64", "arm64", "riscv64", "s390x"],
                    "build-for": ["s390x"],
                }
            },
            id="implicit-build-for",
        ),
        pytest.param(
            {"ppc64el": {"build-on": ["amd64", "riscv64"]}},
            {"ppc64el": {"build-on": ["amd64", "riscv64"], "build-for": ["ppc64el"]}},
            id="only-build-on-valid-name",
        ),
        pytest.param(
            {"all": {"build-on": "riscv64"}},
            {"all": {"build-on": ["riscv64"], "build-for": ["all"]}},
            id="lazy-all",
        ),
        pytest.param(
            {"s390x": {"build-on": "ppc64el", "build-for": None}},
            {"s390x": {"build-on": ["ppc64el"], "build-for": ["s390x"]}},
            id="null-build-for-valid-name",
        ),
        pytest.param(
            {
                "jammy": {
                    "build-on": ["ubuntu@22.04:amd64"],
                    "build-for": ["ubuntu@22.04:amd64"],
                },
                "ubuntu@24.04:riscv64": None,
            },
            {
                "jammy": {
                    "build-on": ["ubuntu@22.04:amd64"],
                    "build-for": ["ubuntu@22.04:amd64"],
                },
                "ubuntu@24.04:riscv64": {
                    "build-on": ["ubuntu@24.04:riscv64"],
                    "build-for": ["ubuntu@24.04:riscv64"],
                },
            },
            id="multi-platform",
        ),
    ],
)
def test_get_platforms(
    real_project_service: ProjectService,
    platforms: dict[str, dict[str, list[str] | None]],
    expected,
):
    real_project_service._load_raw_project = lambda: {"platforms": platforms}

    first_platforms = real_project_service.get_platforms()

    assert first_platforms == expected

    # Mutating this should not affect future calls.
    assert "foo" not in first_platforms
    first_platforms["foo"] = {"build-on": [], "build-for": []}
    assert "foo" not in real_project_service.get_platforms()


@pytest.mark.parametrize(
    ("platforms", "match"),
    [
        pytest.param(None, "should be a valid dictionary", id="platforms-null"),
        pytest.param(
            {"invalid": None},
            r"should be a valid dictionary.+'platforms.invalid'",
            id="invalid-shorthand",
        ),
        pytest.param(
            {"my-pf": {"build-on": ["amd66"], "build-for": ["all"]}},
            "'amd66' is not a valid Debian architecture",
            id="invalid-build-on",
        ),
        pytest.param(
            {"mine": {"build-on": ["all"], "build-for": ["all"]}},
            r"'all' cannot be used for 'build-on' \(in field 'platforms.mine.build-on', input: \['all'\]\)",
            id="build-on-all",
        ),
        pytest.param(
            {"mine": {"build-on": ["amd64"], "build-for": ["any"]}},
            r"'any' is not a valid Debian architecture\.",
            id="build-for-any",
        ),
        pytest.param(
            {"my-platform": {"build-on": ["ppc64el"]}},
            r"'build-for' required in 'platforms.my-platform'",
            id="only-build-on-bad-name",
        ),
        pytest.param(
            {"all": None},
            r"input should be a valid dictionary.+'platforms.all'",
            id="invalid-short-name",
        ),
        pytest.param(
            {"my-platform": "amd64"},
            r"input should be a valid dictionary.+'platforms.my-platform'",
            id="platform-is-string",
        ),
        pytest.param(
            {"amd64": ["amd64"]},
            r"input should be a valid dictionary.+'platforms.amd64'",
            id="platform-is-list",
        ),
        pytest.param(
            "amd64",
            r"input should be a valid dictionary.+'platforms'",
            id="platforms-is-string",
        ),
        pytest.param(
            ["amd64"],
            r"input should be a valid dictionary.+'platforms'",
            id="platforms-is-list",
        ),
        pytest.param(
            {"ubuntu@26.04:riscv64": None},
            r"^Testcraft does not support multi-base platforms$",
            id="implicit-multi-base",
        ),
        pytest.param(
            {
                "something": {
                    "build-on": ["ubuntu@26.04:riscv64"],
                    "build-for": ["ubuntu@26.04:riscv64"],
                }
            },
            r"^Testcraft does not support multi-base platforms$",
            id="explicit-multi-base",
        ),
    ],
)
def test_get_platforms_bad_value(
    real_project_service: ProjectService, platforms, match
):
    real_project_service._load_raw_project = lambda: {"platforms": platforms}
    # We have extra checks if we don't support multi-base.
    real_project_service._app = dataclasses.replace(
        real_project_service._app, supports_multi_base=False
    )

    with pytest.raises(errors.CraftValidationError, match=match):
        real_project_service.get_platforms()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            {},
            ProjectVarInfo.unmarshal({"version": {}, "summary": {}, "description": {}}),
            id="empty",
        ),
        pytest.param(
            {"version": "3.14", "unrelated": "pi"},
            ProjectVarInfo.unmarshal(
                {"version": ProjectVar(value="3.14"), "summary": {}, "description": {}}
            ),
            id="version-set",
        ),
    ],
)
def test_project_vars(real_project_service: ProjectService, data, expected):
    real_project_service._project_vars = real_project_service._create_project_vars(data)

    project_vars = real_project_service.project_vars

    assert project_vars == expected


@given(
    build_on=strategies.sampled_from(craft_platforms.DebianArchitecture),
    build_for=strategies.text(),
    platform=strategies.text(),
)
def test_get_partitions_for(build_on, build_for, platform):
    svc = ProjectService(None, None, project_dir=None)  # ty: ignore[invalid-argument-type]
    assert (
        svc.get_partitions_for(
            platform=platform,
            build_for=build_for,
            build_on=build_on,
        )
        is None
    )


@pytest.mark.parametrize("build_for", [*craft_platforms.DebianArchitecture, "all"])
@pytest.mark.usefixtures("fake_host_architecture")
def test_partitions(
    fake_project_file,
    real_project_service: ProjectService,
    fake_platform: str,
    build_for: str,
):
    real_project_service.configure(build_for=build_for, platform=fake_platform)
    assert real_project_service.partitions is None


@pytest.mark.parametrize(
    ("project_data", "expected"),
    [
        pytest.param({}, {}, id="empty"),
        pytest.param(
            {
                "name": "my-name",
                "version": "1.2.3",
                "parts": {
                    "my-part": {
                        "plugin": "nil",
                        "source-tag": "v$CRAFT_PROJECT_VERSION",
                        "build-environment": [
                            {"BUILD_ON": "$CRAFT_ARCH_BUILD_ON"},
                        ],
                        "override-build": "echo $CRAFT_PROJECT_NAME",
                    }
                },
            },
            {
                "name": "my-name",
                "version": "1.2.3",
                "parts": {
                    "my-part": {
                        "plugin": "nil",
                        "source-tag": "v1.2.3",
                        "build-environment": [
                            {
                                "BUILD_ON": "Placeholder value replaced with fake_host_architecture within the test."
                            },
                        ],
                        "override-build": "echo my-name",
                    }
                },
            },
            id="basic",
        ),
    ],
)
@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture] + ["all"]
)
def test_expand_environment_no_partitions_any_platform(
    real_project_service: ProjectService,
    project_data,
    build_for,
    fake_host_architecture,
    fake_platform,
    expected,
):
    # Get the BUILD_ON environment variable and substitute the fake host architecture.
    expected = copy.deepcopy(expected)
    build_env = (
        expected.get("parts", {}).get("my-part", {}).get("build-environment", [])
    )
    for env_var in build_env:
        if "BUILD_ON" in env_var:
            env_var["BUILD_ON"] = fake_host_architecture

    # This test modifies the project data, so we make a deep copy to handle parametrizations.
    project_data = copy.deepcopy(project_data)

    real_project_service._expand_environment(
        project_data,
        platform=fake_platform,
        build_for=build_for,
        build_on=fake_host_architecture,
    )
    assert project_data == expected


@pytest.mark.parametrize(
    ("project_data", "expected"),
    [
        pytest.param(
            {
                "name": "my-name",
                "version": "1.2.3",
                "parts": {
                    "my-part": {
                        "plugin": "nil",
                        "source-tag": "v$CRAFT_PROJECT_VERSION",
                        "build-environment": [
                            {"BUILD_ON": "$CRAFT_ARCH_BUILD_ON"},
                            {"BUILD_FOR": "$CRAFT_ARCH_BUILD_FOR"},
                        ],
                        "override-build": "echo $CRAFT_PROJECT_NAME",
                    }
                },
            },
            {
                "name": "my-name",
                "version": "1.2.3",
                "parts": {
                    "my-part": {
                        "plugin": "nil",
                        "source-tag": "v1.2.3",
                        "build-environment": [
                            {"BUILD_ON": mock.ANY},
                            {"BUILD_FOR": "riscv64"},
                        ],
                        "override-build": "echo my-name",
                    }
                },
            },
            id="basic",
        ),
    ],
)
def test_expand_environment_for_riscv64(
    real_project_service: ProjectService,
    project_data,
    expected,
    fake_host_architecture,
    fake_platform,
):
    real_project_service._expand_environment(
        project_data,
        platform=fake_platform,
        build_for="riscv64",
        build_on=fake_host_architecture,
    )
    assert project_data == expected


@pytest.mark.parametrize(
    "project_data",
    [
        pytest.param(
            {
                "name": "my-name",
                "version": "1.2.3",
                "parts": {
                    "my-part": {
                        "plugin": "nil",
                        "override-build": "echo $CRAFT_STAGE",
                    }
                },
            },
        ),
    ],
)
@pytest.mark.usefixtures("managed_mode")
def test_expand_environment_managed_mode(
    real_project_service: ProjectService,
    project_data,
    fake_host_architecture,
    fake_platform,
):
    real_project_service._expand_environment(
        project_data,
        platform=fake_platform,
        build_for="riscv64",
        build_on=fake_host_architecture,
    )
    assert project_data["parts"]["my-part"]["override-build"] == "echo /root/stage"


@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.usefixtures("enable_partitions")
def test_expand_environment_stage_dirs(
    project_service: ProjectService,
    build_for: str,
    project_path: pathlib.Path,
    fake_host_architecture,
    fake_platform: str,
):
    # The fake project service generates platforms based on its build-for and platform.
    # This is to ensure that we have dynamic partition sets that can vary based on
    # the platform.
    default_stage_dir = project_path / "stage"
    platform_stage_dir = project_path / f"partitions/{fake_platform}/stage"
    build_for_stage_dir = project_path / f"partitions/{build_for}/stage"
    default_prime_dir = project_path / "prime"
    platform_prime_dir = project_path / f"partitions/{fake_platform}/prime"
    build_for_prime_dir = project_path / f"partitions/{build_for}/prime"
    platform_env = fake_platform.upper().replace("-", "_")
    build_for_env = build_for.upper().replace("-", "_")
    my_part = {
        "plugin": "nil",
        "override-stage": f"echo $CRAFT_STAGE\necho $CRAFT_DEFAULT_STAGE\necho $CRAFT_{platform_env}_STAGE\necho $CRAFT_{build_for_env}_STAGE",
        "override-prime": f"echo $CRAFT_PRIME\necho $CRAFT_DEFAULT_PRIME\necho $CRAFT_{platform_env}_PRIME\necho $CRAFT_{build_for_env}_PRIME",
    }
    data = {"parts": {"my-part": my_part}}
    project_service._expand_environment(
        data,
        platform=fake_platform,
        build_for=build_for,
        build_on=fake_host_architecture,
    )
    assert data["parts"]["my-part"]["override-stage"] == textwrap.dedent(
        f"""\
        echo {default_stage_dir}
        echo {default_stage_dir}
        echo {platform_stage_dir}
        echo {build_for_stage_dir}"""
    )
    assert data["parts"]["my-part"]["override-prime"] == textwrap.dedent(
        f"""\
        echo {default_prime_dir}
        echo {default_prime_dir}
        echo {platform_prime_dir}
        echo {build_for_prime_dir}"""
    )


@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.parametrize(
    "build_on", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.usefixtures("fake_project_file")
def test_preprocess(
    mocker: pytest_mock.MockFixture,
    real_project_service: ProjectService,
    build_for,
    build_on,
    fake_platform,
):
    mock_app_preprocess = mocker.patch.object(
        real_project_service, "_app_preprocess_project"
    )

    project = real_project_service._preprocess(
        build_for=build_for, build_on=build_on, platform=fake_platform
    )

    mock_app_preprocess.assert_called_once_with(
        real_project_service.get_raw(),
        build_on=build_on,
        build_for=build_for,
        platform=fake_platform,
    )

    assert project == real_project_service.get_raw()


@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.parametrize(
    "build_on", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.usefixtures("fake_project_file")
def test_render_for(
    real_project_service: ProjectService, build_for, build_on, fake_platform
):
    result = real_project_service.render_for(
        build_for=build_for, build_on=build_on, platform=fake_platform
    )

    assert result.parts["some-part"]["build-environment"][1]["BUILD_FOR"] == build_for

    # The actual host value can be removed when here when we fix
    # https://github.com/canonical/craft-parts/issues/1018
    expected_build_ons = (
        build_on,
        craft_platforms.DebianArchitecture.from_host().value,
    )
    actual_build_on = result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
    assert actual_build_on in expected_build_ons


@pytest.mark.usefixtures("platform_independent_project", "fake_project_file")
def test_render_for_platform_independent(
    real_project_service: ProjectService,
    fake_host_architecture,
):
    result = real_project_service.render_for(
        build_for="all",
        build_on=fake_host_architecture,
        platform="platform-independent",
    )

    assert (
        result.parts["some-part"]["build-environment"][1]["BUILD_FOR"]
        != fake_host_architecture
    )

    # The actual host value can be removed when here when we fix
    # https://github.com/canonical/craft-parts/issues/1018
    expected_build_ons = (
        fake_host_architecture,
        craft_platforms.DebianArchitecture.from_host().value,
    )
    actual_build_on = result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
    assert actual_build_on in expected_build_ons


@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.parametrize(
    "build_on", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.parametrize("platform", ["invalid"])
@pytest.mark.usefixtures("fake_project_file")
def test_render_for_invalid_platform(
    real_project_service: ProjectService, build_for, build_on, platform
):
    with pytest.raises(errors.InvalidPlatformError) as exc_info:
        real_project_service.render_for(
            build_for=build_for, build_on=build_on, platform=platform
        )

    assert cast(str, exc_info.value.details).startswith("Valid platforms are: '")


@pytest.mark.parametrize(
    ("app_metadata", "expected"),
    [
        ({"enable_for_grammar": False}, None),
        ({"enable_for_grammar": True}, "source-1"),
    ],
    indirect=["app_metadata"],
)
@pytest.mark.usefixtures("fake_project_file")
def test_render_for_grammar(
    real_project_service: ProjectService,
    fake_project_dict,
    mocker,
    app_metadata,
    expected,
):
    """For statements only evaluate when 'enable_for_grammar' is set.

    Note that 'for' is still accepted when 'enable_for_grammar' is false,
    but it won't do anything because it won't match any platforms in craft-grammar.
    """
    project_data = copy.deepcopy(fake_project_dict)
    project_data["parts"] = {
        "part1": {
            "plugin": "nil",
            "source": [
                {"for risky": "source-1"},
                {"for s390x": "source-2"},
            ],
        },
    }
    mocker.patch.object(real_project_service, "_preprocess", return_value=project_data)

    result = real_project_service.render_for(
        build_for="arm64", build_on="riscv64", platform="risky"
    )

    assert result.parts["part1"]["source"] == expected


@pytest.mark.parametrize(
    ("app_metadata"),
    [{"enable_for_grammar": True}],
    indirect=["app_metadata"],
)
@pytest.mark.usefixtures("fake_project_file")
def test_render_for_grammar_dict_duplicate_keys(
    real_project_service: ProjectService,
    fake_project_dict,
    mocker,
    app_metadata,
):
    project_data = copy.deepcopy(fake_project_dict)
    project_data["parts"] = {
        "part1": {
            "plugin": "nil",
            "organize": [
                {
                    "for risky": {
                        "a": "b",
                        "c": "d",
                        "e": "f",
                    }
                },
                {
                    "for s390x": {
                        "g": "h",
                    }
                },
                {
                    "for any": {
                        "foo": "bar",
                        # The following keys conflicts with keys from the the first section
                        "a": "g",
                        "c": "i",
                    }
                },
            ],
        },
    }
    mocker.patch.object(real_project_service, "_preprocess", return_value=project_data)

    with pytest.raises(
        errors.CraftValidationError,
        match=r"Duplicate keys in processed dict \[(?:'c', 'a'|'a', 'c')\] in",
    ):
        real_project_service.render_for(
            build_for="arm64",
            build_on="riscv64",
            platform="risky",
        )


@pytest.mark.usefixtures("enable_overlay", "fake_project_file")
@pytest.mark.parametrize(
    ("build_for", "expected_packages"),
    [
        ("amd64", ["common-pkg", "grub-pc", "grub2-common"]),
        ("arm64", ["common-pkg", "grub-efi-arm64-signed"]),
    ],
)
def test_render_for_grammar_overlay_recommended_packages(
    real_project_service: ProjectService,
    fake_project_dict,
    mocker,
    build_for,
    expected_packages,
):
    project_data = copy.deepcopy(fake_project_dict)
    project_data["parts"] = {
        "packages": {
            "plugin": "nil",
            "overlay-recommended-packages": [
                "common-pkg",
                {"to amd64": ["grub-pc", "grub2-common"]},
                {"to arm64": ["grub-efi-arm64-signed"]},
            ],
        },
    }
    mocker.patch.object(real_project_service, "_preprocess", return_value=project_data)

    result = real_project_service.render_for(
        build_for=build_for, build_on="amd64", platform="risky"
    )

    assert result.parts["packages"]["overlay-recommended-packages"] == expected_packages


@pytest.mark.parametrize(
    "build_for", [*(arch.value for arch in craft_platforms.DebianArchitecture), "all"]
)
@pytest.mark.usefixtures("fake_project_file")
def test_cannot_reconfigure(
    real_project_service: ProjectService, build_for, fake_platform
):
    real_project_service.configure(platform=fake_platform, build_for=build_for)

    # Test that we can't re-render no matter the arguments.
    with pytest.raises(RuntimeError, match="Project is already configured."):
        real_project_service.configure(platform=fake_platform, build_for=build_for)

    with pytest.raises(RuntimeError, match="Project is already configured."):
        real_project_service.configure(platform=fake_platform, build_for=None)

    with pytest.raises(RuntimeError, match="Project is already configured."):
        real_project_service.configure(build_for=build_for, platform=None)

    with pytest.raises(RuntimeError, match="Project is already configured."):
        real_project_service.configure(platform=None, build_for=None)


@pytest.mark.usefixtures("fake_project_file")
def test_configure_bad_build_for(
    real_project_service: ProjectService,
    fake_project_file: pathlib.Path,
):
    """Test that we get a good error message given a bad build-for platform."""
    with pytest.raises(
        errors.CraftValidationError, match="not a valid Debian architecture"
    ):
        real_project_service.configure(platform=None, build_for="invalid")


@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
@pytest.mark.usefixtures("fake_project_file")
def test_get_by_build_for_and_platform(
    real_project_service: ProjectService, build_for, fake_platform
):
    real_project_service.configure(platform=fake_platform, build_for=build_for)
    result = real_project_service.get()
    assert (
        result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
        == craft_platforms.DebianArchitecture.from_host().value
    )
    assert result.parts["some-part"]["build-environment"][1]["BUILD_FOR"] == build_for


@pytest.mark.usefixtures("fake_project_file")
def test_get_by_platform(real_project_service: ProjectService, fake_platform: str):
    real_project_service.configure(platform=fake_platform, build_for=None)
    result = real_project_service.get()
    assert (
        result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
        == craft_platforms.DebianArchitecture.from_host().value
    )
    build_for = cast(dict, result.platforms)[fake_platform].build_for[0]
    assert result.parts["some-part"]["build-environment"][1]["BUILD_FOR"] == build_for


@pytest.mark.usefixtures("fake_project_file")
@pytest.mark.parametrize(
    "build_for", [arch.value for arch in craft_platforms.DebianArchitecture]
)
def test_get_by_build_for(
    real_project_service: ProjectService, build_for: str, fake_host_architecture
):
    try:
        real_project_service.configure(build_for=build_for, platform=None)
    except errors.ProjectGenerationError as exc:
        pytest.skip(f"Not a valid build on/for combo: {exc}")
    # This test takes two paths because not all build-on/build-for combinations are
    # valid. If the combination is valid, we check that we got the expected output.
    # If the combination is invalid, we check that the error was correct.
    try:
        result = real_project_service.get()
    except errors.ProjectGenerationError as exc:
        assert (  # noqa: PT017
            exc.args[0]
            == f"Cannot generate a project that builds on {fake_host_architecture} and builds for {build_for}"
        )
    else:
        assert (
            result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
            == craft_platforms.DebianArchitecture.from_host().value
        )
        assert (
            result.parts["some-part"]["build-environment"][1]["BUILD_FOR"] == build_for
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"build_for": "all"}, id="build-for-all"),
        pytest.param({"platform": "platform-independent"}, id="select-platform"),
        pytest.param({}, id="empty"),
    ],
)
@pytest.mark.usefixtures("platform_independent_project", "fake_project_file")
def test_get_platform_independent(
    real_project_service: ProjectService, fake_host_architecture, kwargs
):
    configure_args = {"build_for": None, "platform": None}
    configure_args.update(kwargs)
    real_project_service.configure(**configure_args)
    result = real_project_service.get()

    assert (
        result.parts["some-part"]["build-environment"][0]["BUILD_ON"]
        == fake_host_architecture
    )
    assert result.parts["some-part"]["build-environment"][1]["BUILD_FOR"] not in (
        fake_host_architecture,
        "all",
    )


def test_get_not_configured(real_project_service: ProjectService):
    with pytest.raises(RuntimeError, match="Project not configured yet."):
        real_project_service.get()


@pytest.mark.usefixtures("fake_project_file")
def test_get_already_rendered(real_project_service: ProjectService):
    real_project_service.configure(platform=None, build_for=None)
    rendered = real_project_service.get()

    assert real_project_service.get() is rendered


def test_mandatory_adoptable_fields(
    app_metadata, real_project_service: ProjectService, fake_project_file: pathlib.Path
):
    """Verify if mandatory adoptable fields are defined if not using adopt-info."""
    real_project_service._app = dataclasses.replace(
        app_metadata, mandatory_adoptable_fields=["version", "license"]
    )

    project_yaml = fake_project_file.read_text()
    fake_project_file.write_text(project_yaml.replace("license:", "# licence:"))

    real_project_service.configure(platform=None, build_for=None)
    with pytest.raises(errors.CraftValidationError) as exc_info:
        _ = real_project_service.get()

    assert (
        str(exc_info.value)
        == "'adopt-info' not set and required fields are missing: 'license'"
    )


@freezegun.freeze_time("2025-06-01")
@pytest.mark.parametrize(
    ("base", "build_base"),
    [
        pytest.param("bare", "ubuntu@24.04", id="bare-base"),
        ("ubuntu@22.04", None),
        ("ubuntu@24.04", None),
        pytest.param("ubuntu@25.10", "ubuntu@devel", id="devel-on-devel"),
        pytest.param("nonexistent@0.0", None, id="nonexistent-base"),
        pytest.param("ubuntu@22.04", "ubuntu@devel", id="build-on-devel"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_is_supported(
    real_project_service: ProjectService, base: str, build_base: str | None
):
    real_project_service.configure(platform=None, build_for=None)
    raw_project = real_project_service._load_raw_project()
    if build_base:
        raw_project["build-base"] = build_base
    raw_project["base"] = base

    real_project_service.check_base_is_supported()


@freezegun.freeze_time("2027-01-01")
@pytest.mark.parametrize(
    ("base", "build_base"),
    [
        ("ubuntu@16.04", None),
        ("ubuntu@18.04", None),
        ("ubuntu@20.04", None),
        pytest.param("ubuntu@25.10", None, id="interim-base-eol"),
        pytest.param("ubuntu@24.04", "ubuntu@25.04", id="interim-build-base-eol"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_is_supported_error(
    real_project_service: ProjectService, base: str, build_base: str | None
):
    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get().base = base
    if build_base:
        real_project_service.get().build_base = build_base

    with pytest.raises(
        errors.CraftValidationError,
        match=r"(Build b|B)ase '[a-z]+@\d+\.\d+' has reached end-of-life.",
    ):
        real_project_service.check_base_is_supported()


@freezegun.freeze_time("2026-06-01")
@pytest.mark.parametrize(
    ("base", "build_base", "expected_date"),
    [
        pytest.param("bare", "ubuntu@24.04", None, id="bare-base"),
        ("ubuntu@22.04", None, None),
        ("ubuntu@24.04", None, None),
        pytest.param("ubuntu@25.10", "ubuntu@devel", None, id="build-on-devel"),
        pytest.param("ubuntu@25.10", None, dt.date(2026, 7, 9), id="eol-soon"),
        pytest.param("bare", "ubuntu@25.10", dt.date(2026, 7, 9), id="bare-eol-soon"),
        pytest.param("nonexistent@0.0", None, None, id="nonexistent-base"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_eol_soon_date(
    real_project_service: ProjectService,
    base: str,
    build_base: str | None,
    expected_date: dt.date | None,
):
    real_project_service.configure(platform=None, build_for=None)
    raw_project = real_project_service._load_raw_project()
    if build_base:
        raw_project["build-base"] = build_base
    raw_project["base"] = base

    assert real_project_service.base_eol_soon_date() == expected_date


@freezegun.freeze_time("2027-01-01")
@pytest.mark.parametrize(
    ("base", "build_base", "expected"),
    [
        ("ubuntu@22.04", None, False),
        pytest.param("ubuntu@16.04", None, True, id="eol-base"),
        pytest.param("bare", "ubuntu@16.04", True, id="eol-build-base"),
        pytest.param("ubuntu@22.04", "ubuntu@devel", False, id="devel-build-base"),
        pytest.param("bare", "ubuntu@devel", False, id="devel-build-base-no-base"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_is_effective_base_eol(
    real_project_service: ProjectService,
    base: str,
    build_base: str | None,
    expected: bool,
):
    real_project_service.configure(platform=None, build_for=None)
    raw_project = real_project_service._load_raw_project()
    if build_base:
        raw_project["build-base"] = build_base
    raw_project["base"] = base

    assert real_project_service.is_effective_base_eol() is expected


@freezegun.freeze_time("2027-01-01")
@pytest.mark.parametrize(
    ("base", "build_base"),
    [
        pytest.param("nonexistent@0.0", None, id="nonexistent-distribution"),
        pytest.param("ubuntu@99.99", None, id="unknown-ubuntu-series"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_is_effective_base_eol_unknown_base_raises(
    real_project_service: ProjectService,
    base: str,
    build_base: str | None,
):
    real_project_service.configure(platform=None, build_for=None)
    raw_project = real_project_service._load_raw_project()
    if build_base:
        raw_project["build-base"] = build_base
    raw_project["base"] = base

    with pytest.raises((UnknownDistributionError, UnknownVersionError)):
        real_project_service.is_effective_base_eol()


@freezegun.freeze_time("2027-01-01")
@pytest.mark.parametrize(
    ("base", "build_base"),
    [
        ("ubuntu@18.04", None),
        ("ubuntu@20.04", None),
        pytest.param("bare", "ubuntu@20.04", id="esm-build-base"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_is_supported_esm_infra(
    real_project_service: ProjectService, base: str, build_base: str | None
):
    """A base in Expanded Security Maintenance is maintained with esm-infra."""
    real_project_service._pro_services = util.ProServices(["esm-infra"])
    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get().build_base = build_base
    real_project_service.get().base = base

    real_project_service.check_base_is_supported()
    assert real_project_service.is_effective_base_eol() is False


@freezegun.freeze_time("2027-01-01")
@pytest.mark.parametrize(
    ("base", "pro_services"),
    [
        pytest.param("ubuntu@20.04", None, id="no-pro"),
        pytest.param("ubuntu@20.04", util.ProServices([]), id="empty"),
        pytest.param("ubuntu@20.04", util.ProServices(["esm-apps"]), id="esm-apps"),
        pytest.param("ubuntu@20.04", util.ProServices(["fips-updates"]), id="fips"),
        pytest.param(
            "ubuntu@25.10", util.ProServices(["esm-infra"]), id="interim-no-esm"
        ),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_is_supported_esm_infra_error(
    real_project_service: ProjectService,
    base: str,
    pro_services: util.ProServices | None,
):
    """Only esm-infra extends support, and only for bases that have ESM."""
    real_project_service._pro_services = pro_services
    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get().base = base

    with pytest.raises(
        errors.CraftValidationError,
        match=r"Base '[a-z]+@\d+\.\d+' has reached end-of-life.",
    ):
        real_project_service.check_base_is_supported()
    assert real_project_service.is_effective_base_eol() is True


@pytest.mark.parametrize(
    ("today", "expected_date"),
    [
        pytest.param("2027-01-01", None, id="esm-not-ending"),
        pytest.param("2030-03-01", dt.date(2030, 4, 23), id="esm-ending-soon"),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_eol_soon_date_esm_infra(
    real_project_service: ProjectService, today: str, expected_date: dt.date | None
):
    """With esm-infra, the end-of-life date is the end of ESM."""
    real_project_service._pro_services = util.ProServices(["esm-infra"])
    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get().base = "ubuntu@20.04"

    with freezegun.freeze_time(today):
        assert real_project_service.base_eol_soon_date() == expected_date


@freezegun.freeze_time("2027-01-01")
@pytest.mark.usefixtures("fake_project_file")
def test_check_base_is_supported_esm_infra_app_override(
    monkeypatch: pytest.MonkeyPatch, real_project_service: ProjectService
):
    """Apps that override _is_supported_on with its usual signature still work."""
    original = ProjectService._is_supported_on

    def _app_is_supported_on(*, base: craft_platforms.DistroBase, date: dt.date):
        return original(base=base, date=date)

    monkeypatch.setattr(
        ProjectService, "_is_supported_on", staticmethod(_app_is_supported_on)
    )
    real_project_service._pro_services = util.ProServices(["esm-infra"])
    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get().base = "ubuntu@20.04"

    real_project_service.check_base_is_supported()
    assert real_project_service.is_effective_base_eol() is False
    assert real_project_service.base_eol_soon_date() is None


def test_deep_update(fake_project_file, real_project_service: ProjectService):
    """Test the deep update of a project model."""
    fake_project_file.write_text(
        textwrap.dedent(
            """
            name: test-project
            platforms:
              riscv64:
            version: "1.0"
            summary: fake project
            description: A fake project for testing deep_update
            parts:
              some-part:
                plugin: nil
              other-part:
                plugin: nil
                source: other-source
            """
        )
    )

    real_project_service.configure(platform=None, build_for=None)
    real_project_service.get()
    real_project_service.deep_update(
        {
            "name": "updated-name",
            "parts": {
                "some-part": {
                    "source": "new-source",
                },
            },
        }
    )

    assert real_project_service.get() == models.Project.unmarshal(
        {
            "name": "updated-name",
            "platforms": {"riscv64": None},
            "version": "1.0",
            "summary": "fake project",
            "description": "A fake project for testing deep_update",
            "parts": {
                "some-part": {
                    "plugin": "nil",
                    "source": "new-source",
                },
                "other-part": {
                    "plugin": "nil",
                    "source": "other-source",
                },
            },
        }
    )


@pytest.mark.parametrize(
    ("pro_services", "expect_called"),
    [
        pytest.param(None, False, id="none"),
        pytest.param(util.ProServices([]), False, id="empty"),
        pytest.param(util.ProServices(["esm-apps"]), True, id="one-service"),
        pytest.param(
            util.ProServices(["esm-apps", "fips-updates"]), True, id="multiple-services"
        ),
    ],
)
@pytest.mark.usefixtures("fake_project_file")
def test_render_for_validates_pro_project(
    mocker,
    real_project_service,
    fake_host_architecture,
    fake_platform,
    pro_services,
    expect_called,
):
    """Validate Pro services when rendering the project."""
    real_project_service._pro_services = pro_services
    mock_validate = mocker.patch.object(
        util.ProServices, "validate_project", autospec=True
    )

    project = real_project_service.render_for(
        build_for=fake_host_architecture,
        build_on=fake_host_architecture,
        platform=fake_platform,
    )

    if expect_called:
        mock_validate.assert_called_once_with(pro_services, project)
    else:
        mock_validate.assert_not_called()


SAMPLE_VALID_PART_NAMES = ["my-part", "yourpart", "our_part", "a part name with spaces"]
SAMPLE_INVALID_USER_PART_NAMES = ["a/part/name/with/slashes"]
SAMPLE_STRICT_PART_NAME_BASES = [
    "ubuntu@26.04",
    "ubuntu@26.10",
    "debian@unstable",
    "unknown-base@forever",
]


@pytest.mark.parametrize("base", _const.BASES_ALLOW_SLASH_IN_PART_NAME)
@pytest.mark.parametrize(
    "part_name", [*SAMPLE_VALID_PART_NAMES, *SAMPLE_INVALID_USER_PART_NAMES]
)
def test_part_names_on_legacy_base(
    real_project_service: ProjectService, base: str | None, part_name: str
):
    """Test that bases such as Ubuntu 24.04 still allow a / in a part name."""

    project_dict: dict[str, Any] = {
        "base": base,
        "parts": {part_name: {"plugin": "nil"}},
    }

    real_project_service._validate_user_provided_part_names(project_dict)

    # And we expect the same with only a build-base
    project_dict["build-base"] = project_dict.pop("base")

    real_project_service._validate_user_provided_part_names(project_dict)


@pytest.mark.parametrize("base", SAMPLE_STRICT_PART_NAME_BASES)
@pytest.mark.parametrize("part_name", SAMPLE_VALID_PART_NAMES)
def test_valid_part_names_on_future_base(
    real_project_service: ProjectService, base: str | None, part_name: str
):
    """Test that future bases disallow the / character in user-provided part names."""

    project_dict: dict[str, Any] = {
        "base": base,
        "parts": {part_name: {"plugin": "nil"}},
    }

    real_project_service._validate_user_provided_part_names(project_dict)

    # And we expect the same with only a build-base
    project_dict["build-base"] = project_dict.pop("base")

    real_project_service._validate_user_provided_part_names(project_dict)


@pytest.mark.parametrize("base", SAMPLE_STRICT_PART_NAME_BASES)
@pytest.mark.parametrize("part_name", SAMPLE_INVALID_USER_PART_NAMES)
def test_invalid_part_names_on_future_base(
    real_project_service: ProjectService, base: str | None, part_name: str
):
    """Test that future bases disallow the / character in user-provided part names."""

    project_dict: dict[str, Any] = {
        "base": base,
        "parts": {part_name: {"plugin": "nil"}},
    }

    with pytest.raises(CraftValidationError, match=re.escape(part_name)):
        real_project_service._validate_user_provided_part_names(project_dict)

    # And we expect the same with only a build-base
    project_dict["build-base"] = project_dict.pop("base")

    with pytest.raises(CraftValidationError, match=re.escape(part_name)):
        real_project_service._validate_user_provided_part_names(project_dict)


@pytest.mark.usefixtures("enable_build_slices")
@pytest.mark.parametrize("app_metadata", [{"enable_build_slices": True}], indirect=True)
def test_apply_build_slices(real_project_service: ProjectService):
    """Create a part for root-level build-slices."""
    build_slices = ["bash_bins", "base-files_base"]
    project_dict: dict[str, Any] = {
        "build-slices": build_slices,
        "parts": {"my-part": {"plugin": "nil"}},
    }

    real_project_service._apply_build_slices(project_dict)

    assert project_dict["parts"] == {
        "my-part": {"plugin": "nil"},
        "craft/build-slices": {
            "plugin": "nil",
            "build-slices": build_slices,
        },
    }


@pytest.mark.usefixtures("enable_build_slices")
@pytest.mark.parametrize("app_metadata", [{"enable_build_slices": True}], indirect=True)
@pytest.mark.parametrize(
    "build_slices",
    [
        pytest.param(["bash_bins"], id="with-slices"),
        pytest.param([], id="empty-slices"),
        pytest.param(None, id="null-slices"),
    ],
)
def test_apply_build_slices_part_already_exists(
    real_project_service: ProjectService, build_slices
):
    """Error when the build-slices part name already exists."""
    part_name = "craft/build-slices"
    project_dict: dict[str, Any] = {
        "build-slices": build_slices,
        "parts": {part_name: {"plugin": "nil"}},
    }

    with pytest.raises(
        CraftValidationError, match=re.escape(f"{part_name!r} is reserved")
    ):
        real_project_service._apply_build_slices(project_dict)


@pytest.mark.usefixtures("enable_build_slices")
@pytest.mark.parametrize("app_metadata", [{"enable_build_slices": True}], indirect=True)
@pytest.mark.parametrize(
    "build_slices",
    [
        pytest.param([], id="empty-slices"),
        pytest.param(None, id="null-slices"),
    ],
)
def test_apply_build_slices_empty_or_null(
    real_project_service: ProjectService, build_slices
):
    """No-op when build-slices is an empty list or null."""
    project_dict: dict[str, Any] = {
        "build-slices": build_slices,
        "parts": {"my-part": {"plugin": "nil"}},
    }

    real_project_service._apply_build_slices(project_dict)

    assert project_dict["parts"] == {"my-part": {"plugin": "nil"}}


@pytest.mark.parametrize(
    "app_metadata",
    [
        pytest.param({"enable_build_slices": True}, id="enabled"),
        pytest.param({"enable_build_slices": False}, id="disabled"),
    ],
    indirect=True,
)
def test_apply_build_slices_no_slices(real_project_service: ProjectService):
    """No-op when build-slices aren't present."""
    project_dict: dict[str, Any] = {
        "parts": {"my-part": {"plugin": "nil"}},
    }

    real_project_service._apply_build_slices(project_dict)

    assert project_dict == {"parts": {"my-part": {"plugin": "nil"}}}


# enable_build_slices fixture is *not* used
def test_apply_build_slices_unsupported(real_project_service: ProjectService):
    """Error when build-slices are unsupported."""
    project_dict: dict[str, Any] = {
        "build-slices": ["bash_bins", "base-files_base"],
        "parts": {"my-part": {"plugin": "nil"}},
    }

    with pytest.raises(
        CraftValidationError, match="does not support the 'build-slices' key"
    ):
        real_project_service._apply_build_slices(project_dict)
