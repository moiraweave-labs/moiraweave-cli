"""Offline recovery safeguards, independent of Docker."""

import json
import tarfile
from pathlib import Path

import pytest

from moira_cli import backups
from moira_cli.handlers.project import ProjectHandler


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir()
    ProjectHandler(repo_root=root).init_workspace()
    (root / ".moiraweave/auth.json").write_text("private token")
    (root / ".moiraweave/artifacts/result").write_text("example")
    return root


@pytest.fixture
def snapshot(workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    output = tmp_path / "snapshot"
    with monkeypatch.context() as patch:
        patch.setattr(backups, "_project", lambda *a, **k: "example")
        patch.setattr(
            backups, "_transfer", lambda volume, path, **k: path.write_text(volume)
        )
        backups.backup(workspace, output)
    return output


def test_private_snapshot(snapshot: Path) -> None:
    backups.verify(snapshot)
    assert snapshot.stat().st_mode & 0o077 == 0
    with tarfile.open(snapshot / backups.PARTS[0]) as archive:
        assert ".env" in archive.getnames()
        assert ".moiraweave/artifacts/result" in archive.getnames()
        assert ".moiraweave/auth.json" not in archive.getnames()


@pytest.mark.parametrize("part", backups.PARTS)
def test_corrupt_backup_does_not_create_target(snapshot: Path, part: str) -> None:
    (snapshot / part).write_bytes(b"bad")
    target = snapshot.parent / "other"
    with pytest.raises(ValueError, match="Checksum mismatch"):
        backups.restore(snapshot, target)
    assert not target.exists()


def test_never_replace_workspace(snapshot: Path, workspace: Path) -> None:
    with pytest.raises(FileExistsError):
        backups.restore(snapshot, workspace)
    assert (workspace / ".moiraweave/auth.json").read_text() == "private token"


def test_existing_volume_blocks_restore(
    snapshot: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def docker(*args: str, **kwargs: object) -> str:
        if args[0] == "compose":
            return json.dumps(
                {
                    "name": "other",
                    "volumes": {
                        key: {"name": f"other_{key}"} for key in backups.VOLUMES
                    },
                }
            )
        if args[0] == "ps":
            return ""
        assert args == ("volume", "ls", "-q")
        return "other_qdrant_data"

    monkeypatch.setattr(backups, "_docker", docker)
    target = snapshot.parent / "other"
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        backups.restore(snapshot, target)
    assert not target.exists()


def test_reject_links_and_remove_partial_backup(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backups, "_project", lambda *a, **k: "test")
    (workspace / ".moiraweave/artifacts/link").symlink_to(workspace / ".env")
    output = tmp_path / "snapshot"
    with pytest.raises(ValueError, match="Unsupported link"):
        backups.backup(workspace, output)
    assert not output.exists()


def test_restore_renews_generated_project_before_volume_checks(
    workspace: Path, snapshot: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = (workspace / "docker-compose.yml").read_bytes()
    target = snapshot.parent / "recovered"

    def check(root: Path, *, restoring: bool) -> str:
        assert restoring
        content = (root / "docker-compose.yml").read_bytes()
        assert content.startswith(b"name: mw-recovered-")
        assert content.partition(b"\n")[2] == original.partition(b"\n")[2]
        raise ValueError("checked new name")

    monkeypatch.setattr(backups, "_project", check)
    with pytest.raises(ValueError, match="checked new name"):
        backups.restore(snapshot, target)
    assert (workspace / "docker-compose.yml").read_bytes() == original


@pytest.mark.parametrize("header", ["", "name: user-defined\n"])
def test_preserve_legacy_and_custom_names(tmp_path: Path, header: str) -> None:
    compose = tmp_path / "docker-compose.yml"
    content = header + "services: {}\n"
    compose.write_text(content)
    backups.renew_restored_project(tmp_path)
    assert compose.read_text() == content
