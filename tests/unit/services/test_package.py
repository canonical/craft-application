#  This file is part of craft-application.
#
#  Copyright 2023 Canonical Ltd.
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
"""Tests for PackageService."""

from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
from typing import TYPE_CHECKING

import pytest
from craft_application import errors, models, util
from craft_application.services import package

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def fake_project_dict(request, fake_project_yaml: str):
    """Drop fields and add adopt-info to the project file."""
    data = util.safe_yaml_load(fake_project_yaml)
    data["adopt-info"] = "some-part"

    # delete fields from project
    for field in getattr(request, "param", []):
        data.pop(field, None)

    return data


class FakePackageService(package.PackageService):
    def pack(self, prime_dir: Path, dest: Path) -> list[Path]:
        """Create a fake package."""
        raise NotImplementedError

    @property
    def metadata(self) -> models.BaseMetadata:
        return models.BaseMetadata()


class ST160PackageService(FakePackageService):
    def get_artifacts(self) -> dict[str | None, pathlib.Path]:
        return {None: pathlib.Path("artifact")}

    def _pack(self, *, name: str | None = None, path: Path) -> None:
        return None


class MultiArtifactPackageService(FakePackageService):
    def __init__(
        self, app_metadata, fake_services, *, artifacts: dict[str | None, Path]
    ):
        super().__init__(app_metadata, fake_services)
        self._artifacts = artifacts
        self.packed: list[tuple[str | None, Path]] = []

    def get_artifacts(self) -> dict[str | None, pathlib.Path]:
        return self._artifacts

    def _pack(self, *, name: str | None = None, path: Path) -> None:
        self.packed.append((name, path))


class UpdatingPackageService(MultiArtifactPackageService):
    def __init__(
        self,
        app_metadata,
        fake_services,
        *,
        artifacts: dict[str | None, Path],
        project_updated: bool,
    ):
        super().__init__(app_metadata, fake_services, artifacts=artifacts)
        self._next_project_updated = project_updated

    def _extra_project_updates(self) -> bool:
        return self._next_project_updated


class DecoratedPackageService(FakePackageService):
    @package.package_file("metadata.yaml")
    def _metadata(self, partition: str | None = None) -> str:
        return "metadata"

    @package.package_file("meta/default.yaml", partition_re="default")
    def _default_only(self, partition: str | None = None) -> str:
        return f"default:{partition}"

    @package.package_file("meta/other.yaml", partition_re="other")
    def _other_only(self, partition: str | None = None) -> str:
        return f"other:{partition}"


class InheritedDecoratedPackageService(DecoratedPackageService):
    @package.package_file("meta/inherited.yaml", partition_re="default")
    def _inherited_only(self, partition: str | None = None) -> str:
        return f"inherited:{partition}"


class OverriddenDecoratedPackageService(DecoratedPackageService):
    @package.package_file("meta/replaced.yaml", partition_re="default")
    def _default_only(self, partition: str | None = None) -> str:
        return f"replaced:{partition}"


def test_package_file_rejects_absolute_paths():
    with pytest.raises(ValueError, match="must be relative"):

        class InvalidPackageService(FakePackageService):
            @package.package_file("/metadata.yaml")
            def _metadata(self, partition: str | None = None) -> str:
                return "metadata"


def test_package_file_rejects_parent_directory_traversals():
    with pytest.raises(ValueError, match="must not contain parent directory"):

        class InvalidPackageService(FakePackageService):
            @package.package_file("../metadata.yaml")
            def _metadata(self, partition: str | None = None) -> str:
                return "metadata"


def test_write_metadata(tmp_path, app_metadata, fake_project, fake_services):
    service = FakePackageService(app_metadata, fake_services)
    metadata_file = tmp_path / "metadata.yaml"
    assert not metadata_file.exists()

    service.write_metadata(tmp_path)

    assert metadata_file.is_file()
    metadata = models.BaseMetadata.from_yaml_file(metadata_file)
    assert metadata == service.metadata


def test_package_service_supports_conditional_repack_false(
    app_metadata, fake_project, fake_services
):
    service = FakePackageService(app_metadata, fake_services)

    assert service.supports_conditional_repack is False


def test_package_service_supports_conditional_repack_true(
    app_metadata, fake_project, fake_services
):
    service = ST160PackageService(app_metadata, fake_services)

    assert service.supports_conditional_repack is True


def test_needs_packing_true_when_lifecycle_requires_repack(
    app_metadata, fake_project, fake_services, mocker
):
    service = ST160PackageService(app_metadata, fake_services)
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=True)

    assert service.needs_packing(None) is True


@pytest.mark.parametrize(
    "app_metadata",
    [{"always_repack": True}],
    indirect=True,
)
def test_needs_packing_true_when_always_repack_enabled(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    artifact_path = tmp_path / "artifact"
    artifact_path.touch()
    service = MultiArtifactPackageService(
        app_metadata, fake_services, artifacts={None: artifact_path}
    )
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=False)

    assert service.needs_packing(None) is True


def test_needs_packing_true_when_artifact_missing(
    app_metadata, fake_project, fake_services, mocker
):
    service = ST160PackageService(app_metadata, fake_services)
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=False)

    assert service.needs_packing(None) is True


def test_needs_packing_false_when_artifact_exists(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    artifact_path = tmp_path / "artifact"
    artifact_path.touch()
    service = MultiArtifactPackageService(
        app_metadata, fake_services, artifacts={None: artifact_path}
    )
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=False)

    assert service.needs_packing(None) is False


def test_needs_packing_false_when_no_parts(
    app_metadata, fake_project, fake_services, tmp_path, emitter
):
    """When the project has no parts, no artifact should require packing."""
    artifact_path = tmp_path / "artifact"
    artifact_path.touch()
    fake_services.get("project").set(fake_project)
    service = MultiArtifactPackageService(
        app_metadata, fake_services, artifacts={None: artifact_path}
    )
    # adopt-info must name a part, so it goes with the parts.
    fake_project.adopt_info = None
    fake_project.parts = {}

    assert service.needs_packing(None) is False
    emitter.assert_debug("No parts to pack, skipping.")


@pytest.mark.parametrize(
    ("project_updated", "expected"),
    [(True, True), (False, False)],
)
def test_needs_packing_uses_extra_project_updates_result(
    app_metadata,
    fake_project,
    fake_services,
    mocker,
    tmp_path,
    project_updated,
    expected,
):
    artifact_path = tmp_path / "artifact"
    artifact_path.touch()
    service = UpdatingPackageService(
        app_metadata,
        fake_services,
        artifacts={None: artifact_path},
        project_updated=project_updated,
    )
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=False)

    service.update_project()

    assert service.needs_packing(None) is expected


def test_pack_artifacts_only_packs_needed_artifacts(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    artifacts = {
        None: tmp_path / "main.tar.zst",
        "tools": tmp_path / "tools.tar.zst",
    }
    artifacts["tools"].touch()
    service = MultiArtifactPackageService(
        app_metadata, fake_services, artifacts=artifacts
    )
    mocker.patch.object(type(service._services.lifecycle), "requires_repack", new=False)

    result = service.pack_artifacts()

    assert result == {None: True, "tools": False}
    assert service.packed == [(None, artifacts[None])]


def test_package_files_without_partition_filter(
    app_metadata, fake_project, fake_services
):
    service = DecoratedPackageService(app_metadata, fake_services)

    assert service._package_files() == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/default.yaml"),
            method_name="_default_only",
            partition_re="default",
        ),
    ]


def test_package_files_filtered_for_partition(
    app_metadata, fake_project, fake_services
):
    service = DecoratedPackageService(app_metadata, fake_services)

    assert service._package_files("default") == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/default.yaml"),
            method_name="_default_only",
            partition_re="default",
        ),
    ]


def test_package_files_match_default_partition_for_unnamed_artifact(
    app_metadata, fake_project, fake_services
):
    service = DecoratedPackageService(app_metadata, fake_services)

    assert service._package_files(None) == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/default.yaml"),
            method_name="_default_only",
            partition_re="default",
        ),
    ]


def test_package_files_filtered_for_different_partition(
    app_metadata, fake_project, fake_services
):
    service = DecoratedPackageService(app_metadata, fake_services)

    assert service._package_files("other") == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/other.yaml"),
            method_name="_other_only",
            partition_re="other",
        ),
    ]


def test_package_files_include_inherited_entries(
    app_metadata, fake_project, fake_services
):
    service = InheritedDecoratedPackageService(app_metadata, fake_services)

    assert service._package_files("default") == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/default.yaml"),
            method_name="_default_only",
            partition_re="default",
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/inherited.yaml"),
            method_name="_inherited_only",
            partition_re="default",
        ),
    ]


def test_package_files_override_base_registration(
    app_metadata, fake_project, fake_services
):
    service = OverriddenDecoratedPackageService(app_metadata, fake_services)

    assert service._package_files("default") == [
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("metadata.yaml"),
            method_name="_metadata",
            partition_re=None,
        ),
        package.PackageFileEntry(
            relative_path=pathlib.PurePosixPath("meta/replaced.yaml"),
            method_name="_default_only",
            partition_re="default",
        ),
    ]


def test_pack_state_compatibility_views_from_canonical_shape():
    state = models.PackState(
        artifacts=[
            models.PackedArtifact(name=None, path=pathlib.Path("package.tar.zst")),
            models.PackedArtifact(name="tools", path=pathlib.Path("tools.tar.zst")),
        ]
    )

    assert state.artifact == pathlib.Path("package.tar.zst")
    assert state.resources == {"tools": pathlib.Path("tools.tar.zst")}


def test_pack_state_named_default_artifact_does_not_collide():
    state = models.PackState(
        artifacts=[
            models.PackedArtifact(name=None, path=pathlib.Path("main.tar.zst")),
            models.PackedArtifact(name="default", path=pathlib.Path("default.tar.zst")),
        ]
    )

    assert state.artifact == pathlib.Path("main.tar.zst")
    assert state.resources == {"default": pathlib.Path("default.tar.zst")}


def test_read_state_accepts_legacy_artifact_and_resources(
    app_metadata, fake_project, fake_services, fake_platform, mocker
):
    service = FakePackageService(app_metadata, fake_services)
    fake_services.get("build_plan").set_platforms(fake_platform)
    mocker.patch.object(
        fake_services.get("build_plan"),
        "plan",
        return_value=fake_services.get("build_plan").create_build_plan(
            platforms=fake_platform,
            build_for=None,
            build_on=None,
        )[:1],
    )
    state_service = fake_services.get("state")
    platform = service._build_info.platform

    state_service.set("artifact", platform, value="package.tar.zst")
    state_service.set(
        "resources",
        platform,
        value={"tools": "tools.tar.zst"},
    )

    state = service.read_state()

    assert state.artifact == pathlib.Path("package.tar.zst")
    assert state.resources == {"tools": pathlib.Path("tools.tar.zst")}


@pytest.mark.parametrize(
    ("app_metadata", "fake_project_dict", "result"),
    [
        (
            {
                "project_variables": ["version", "contact"],
                "mandatory_adoptable_fields": ["version", "contact"],
            },
            ["contact"],
            "Project field 'contact' was not set.",
        ),
        (
            {
                "project_variables": ["version", "contact", "title"],
                "mandatory_adoptable_fields": ["version", "contact", "title"],
            },
            ["contact", "title"],
            "Project fields 'contact' and 'title' were not set.",
        ),
    ],
    indirect=["app_metadata", "fake_project_dict"],
)
def test_update_project_variable_unset(
    app_metadata, fake_project, fake_project_dict, fake_services, result
):
    """Test project variables that must be set after the lifecycle runs."""
    service = FakePackageService(
        app_metadata,
        fake_services,
    )

    service._services.lifecycle.project_info.set_project_var(
        "version", "foo", raw_write=True
    )

    with pytest.raises(errors.PartsLifecycleError) as exc_info:
        service.update_project()

    assert str(exc_info.value) == result


@pytest.mark.parametrize(
    ("app_metadata", "fake_project_dict"),
    [
        (
            {
                "project_variables": ["version", "contact"],
                "mandatory_adoptable_fields": ["version"],
            },
            ["contact"],
        ),
        (
            {
                "project_variables": ["version", "contact", "title"],
                "mandatory_adoptable_fields": ["version"],
            },
            ["contact", "title"],
        ),
    ],
    indirect=["app_metadata", "fake_project_dict"],
)
def test_update_project_variable_optional(
    app_metadata,
    fake_project_dict,
    fake_project,
    fake_services,
):
    """Test project variables that can be optionally set."""
    service = FakePackageService(
        app_metadata,
        fake_services,
    )

    service._services.lifecycle.project_info.set_project_var(
        "version", "foo", raw_write=True
    )

    service.update_project()

    assert fake_services.get("project").get().version == "foo"


class AssetPackageService(FakePackageService):
    def __init__(
        self,
        app_metadata,
        fake_services,
        *,
        root: pathlib.Path,
        artifacts: dict[str | None, Path] | None = None,
    ):
        super().__init__(app_metadata, fake_services)
        self.root = root
        self.src = root / "assets" / "foo"
        self.prime = root / "prime"
        self.asset_dest = self.prime / "meta" / "foo"
        self.prime.mkdir(parents=True, exist_ok=True)
        self.artifact = root / "out.artifact"
        self._custom_artifacts = artifacts or {None: self.artifact}
        self.packed_list: list[tuple[str | None, Path]] = []
        self.fail_pack = False

    def get_artifacts(self) -> dict[str | None, pathlib.Path]:
        return self._custom_artifacts

    def _prime_dir_for(self, partition_name: str | None) -> pathlib.Path:
        if partition_name in (None, "default"):
            return self.prime
        part_dir = self.root / f"prime-{partition_name}"
        part_dir.mkdir(parents=True, exist_ok=True)
        return part_dir

    def _gen_extra_assets(self, partition_name: str | None = None):
        if self.src.exists():
            return [(self.src, self.asset_dest)]
        return []

    def _pack(self, *, name: str | None = None, path: Path) -> None:
        if self.fail_pack:
            raise RuntimeError("pack failed")
        self.packed_list.append((name, path))
        files = sorted(
            str(p.relative_to(self._prime_dir_for(name)))
            for p in self._prime_dir_for(name).rglob("*")
            if p.is_file()
        )
        path.write_text("\n".join(files))


class DynamicPackageFileService(AssetPackageService):
    content: str | bool = "content"

    @package.package_file("meta/dynamic.txt")
    def _dynamic_file(self, partition_name: str | None = None) -> str | bool:
        return self.content


class CustomWriteAssetPackageService(AssetPackageService):
    def _write_asset(
        self, source: str | bytes | None | pathlib.Path, destination: pathlib.Path
    ) -> None:
        if isinstance(source, str):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(source.upper())
        else:
            super()._write_asset(source, destination)


def test_pack_artifacts_removes_stale_extra_asset(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    (svc.prime / "bin").write_text("bin")
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")

    assert svc.pack_artifacts() == {None: True}
    assert (svc.prime / "meta" / "foo").is_file()
    assert "meta/foo" in svc.artifact.read_text().split()

    svc.src.unlink()
    assert svc.needs_packing(None) is True
    assert svc.pack_artifacts() == {None: True}
    assert not (svc.prime / "meta" / "foo").exists()
    assert "meta/foo" not in svc.artifact.read_text().split()
    assert len(svc.packed_list) == 2


def test_pack_artifacts_removes_stale_package_file(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = DynamicPackageFileService(app_metadata, fake_services, root=tmp_path)
    (svc.prime / "bin").write_text("bin")

    assert svc.pack_artifacts() == {None: True}
    assert (svc.prime / "meta" / "dynamic.txt").is_file()
    assert "meta/dynamic.txt" in svc.artifact.read_text().split()

    svc.content = False
    assert svc.needs_packing(None) is True
    assert svc.pack_artifacts() == {None: True}
    assert not (svc.prime / "meta" / "dynamic.txt").exists()
    assert "meta/dynamic.txt" not in svc.artifact.read_text().split()
    assert len(svc.packed_list) == 2


def test_needs_packing_true_when_packed_file_no_longer_generated(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")

    assert svc.pack_artifacts() == {None: True}

    svc.src.unlink()
    (svc.prime / "meta" / "foo").unlink(missing_ok=True)

    assert svc.needs_packing(None) is True


def test_stale_cleanup_keeps_file_changed_by_others(
    app_metadata, fake_project, fake_services, mocker, tmp_path, emitter
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")

    assert svc.pack_artifacts() == {None: True}

    svc.src.unlink()
    (svc.prime / "meta" / "foo").write_text("modified-by-part")

    assert svc.pack_artifacts() == {None: True}
    assert (svc.prime / "meta" / "foo").is_file()
    assert (svc.prime / "meta" / "foo").read_text() == "modified-by-part"
    emitter.assert_debug(
        "Keeping .*: it changed after it was written.",
        regex=True,
    )


def test_no_record_matches_previous_behaviour(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.artifact.touch()
    (svc.prime / "meta").mkdir(parents=True, exist_ok=True)
    (svc.prime / "meta" / "foo").write_text("foo")
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")
    # The primed copy must be newer than its source, or it counts as changed.
    os.utime(svc.src, ns=(1_000_000_000, 1_000_000_000))
    os.utime(svc.prime / "meta" / "foo", ns=(2_000_000_000, 2_000_000_000))

    assert not svc._mediation_record_path(None).exists()
    assert svc.needs_packing(None) is False
    assert svc.pack_artifacts() == {None: False}
    assert (svc.prime / "meta" / "foo").is_file()


def test_failed_pack_does_not_update_packed_record(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")

    assert svc.pack_artifacts() == {None: True}
    record = svc._load_mediation_record(None)
    assert record["packed"] == ["meta/foo"]

    svc.src.unlink()
    svc.fail_pack = True

    with pytest.raises(RuntimeError, match="pack failed"):
        svc.pack_artifacts()

    record_after = svc._load_mediation_record(None)
    assert record_after["packed"] == ["meta/foo"]


def test_mediate_records_writes_outside_pack(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    (svc.prime / "bin").write_text("bin")

    dest = svc.prime / "meta" / "outside.txt"
    svc._mediate("outside content", dest, None)

    assert dest.is_file()
    record = svc._load_mediation_record(None)
    assert "meta/outside.txt" in record["mediated"]

    assert svc.needs_packing(None) is True
    assert svc.pack_artifacts() == {None: True}
    assert dest.read_text() == "outside content"
    assert "meta/outside.txt" in svc.artifact.read_text().split()
    assert svc._load_mediation_record(None)["packed"] == ["meta/outside.txt"]


def test_mediated_write_from_previous_run_is_cleaned_up(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    first_run = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    dest = first_run.prime / "meta" / "outside.txt"
    first_run._mediate("outside content", dest, None)
    assert first_run.pack_artifacts() == {None: True}

    next_run = AssetPackageService(app_metadata, fake_services, root=tmp_path)

    assert next_run.needs_packing(None) is True
    assert next_run.pack_artifacts() == {None: True}
    assert not dest.exists()
    assert "meta/outside.txt" not in next_run.artifact.read_text().split()


def test_stale_cleanup_does_not_follow_symlinked_parent(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")
    assert svc.pack_artifacts() == {None: True}
    assert "meta/foo" in svc._load_mediation_record(None)["mediated"]

    external = tmp_path / "external"
    external.mkdir()
    (external / "foo").write_text("foo")
    shutil.rmtree(svc.prime / "meta")
    (svc.prime / "meta").symlink_to(external)
    svc.src.unlink()

    svc.pack_artifacts()

    assert (external / "foo").read_text() == "foo"
    assert svc._load_mediation_record(None)["mediated"] == {}


def test_mediate_does_not_record_write_through_symlinked_parent(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    external = tmp_path / "external"
    external.mkdir()
    (svc.prime / "meta").symlink_to(external)

    svc._mediate("content", svc.prime / "meta" / "foo", None)

    assert (external / "foo").read_text() == "content"
    assert svc._load_mediation_record(None)["mediated"] == {}


@pytest.mark.parametrize("rel", ["../outside/foo", "meta/../../outside/foo"])
def test_stale_cleanup_ignores_record_paths_outside_prime(
    app_metadata, fake_project, fake_services, mocker, tmp_path, rel
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    outside = tmp_path / "outside" / "foo"
    outside.parent.mkdir()
    outside.write_text("foo")
    (svc.prime / "meta").mkdir()
    svc.artifact.touch()
    svc._save_mediation_record(
        {"mediated": {rel: hashlib.sha256(b"foo").hexdigest()}, "packed": []}, None
    )

    assert svc.needs_packing(None) is False
    svc._remove_stale_mediated(None, set())

    assert outside.read_text() == "foo"
    assert svc._load_mediation_record(None)["mediated"] == {}


def test_needs_packing_true_for_stale_mediated_never_packed(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.artifact.touch()
    (svc.prime / "bin").write_text("bin")

    dest = svc.prime / "meta" / "stale.txt"
    svc._mediate("stale content", dest, None)

    record = svc._load_mediation_record(None)
    assert "meta/stale.txt" in record["mediated"]
    assert record["packed"] == []

    # The write belongs to a run that never packed. The next run doesn't
    # write it, so it is stale there.
    next_run = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    assert next_run.needs_packing(None) is True

    assert next_run.pack_artifacts() == {None: True}
    assert not dest.exists()


def test_mediate_respects_write_asset_override(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = CustomWriteAssetPackageService(app_metadata, fake_services, root=tmp_path)
    dest = svc.prime / "meta" / "custom.txt"
    svc._mediate("hello world", dest, None)

    assert dest.read_text() == "HELLO WORLD"

    record = svc._load_mediation_record(None)
    expected_hash = hashlib.sha256(b"HELLO WORLD").hexdigest()
    assert record["mediated"]["meta/custom.txt"] == expected_hash


def test_mediation_record_per_partition(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    tools_artifact = tmp_path / "tools.artifact"
    svc = AssetPackageService(
        app_metadata,
        fake_services,
        root=tmp_path,
        artifacts={None: tmp_path / "out.artifact", "tools": tools_artifact},
    )

    dest_default = svc._prime_dir_for(None) / "meta" / "default.txt"
    dest_tools = svc._prime_dir_for("tools") / "meta" / "tools.txt"

    svc._mediate("default data", dest_default, None)
    svc._mediate("tools data", dest_tools, "tools")

    record_default = svc._load_mediation_record(None)
    record_tools = svc._load_mediation_record("tools")

    assert "meta/default.txt" in record_default["mediated"]
    assert "meta/tools.txt" not in record_default["mediated"]

    assert "meta/tools.txt" in record_tools["mediated"]
    assert "meta/default.txt" not in record_tools["mediated"]


def test_needs_packing_uses_package_file_changed_override(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    """Subclasses (e.g. snapcraft) override _package_file_changed; keep calling it."""
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = DynamicPackageFileService(app_metadata, fake_services, root=tmp_path)
    svc.artifact.parent.mkdir(parents=True, exist_ok=True)
    svc.artifact.touch()
    spy = mocker.patch.object(svc, "_package_file_changed", return_value=True)

    assert svc.needs_packing(None) is True
    spy.assert_called_once()


def test_assets_outside_prime_are_never_deleted(
    app_metadata, fake_project, fake_services, mocker, tmp_path
):
    mocker.patch.object(
        type(fake_services.get("lifecycle")), "requires_repack", new=False
    )
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    svc.asset_dest = tmp_path / "outside" / "foo"
    svc.src.parent.mkdir(parents=True, exist_ok=True)
    svc.src.write_text("foo")
    assert svc.pack_artifacts() == {None: True}
    outside = tmp_path / "outside" / "foo"
    assert outside.is_file()
    assert svc._load_mediation_record(None)["mediated"] == {}

    svc.src.unlink()
    svc.pack_artifacts()

    assert outside.read_text() == "foo"


def test_mediation_record_is_ignored_by_local_sources(
    app_metadata, fake_project, fake_services, tmp_path
):
    # With "source: ." in destructive mode, work_dir is the project dir. The
    # record must live where craft-parts skips it, or every pack sees a
    # changed source and repacks.
    svc = AssetPackageService(app_metadata, fake_services, root=tmp_path)
    dirs = fake_services.get("lifecycle").project_info.dirs

    path = svc._mediation_record_path(None)

    assert path.is_relative_to(dirs.parts_dir)
