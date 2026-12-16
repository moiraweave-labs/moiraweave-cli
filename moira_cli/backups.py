"""Offline snapshots of the default local Compose workspace."""

import hashlib
import json
import shutil
import subprocess
import tarfile
import uuid
from pathlib import Path

from moira_cli.handlers.project import renew_restored_project
from moira_cli.io import load_moiraweave_config

VOLUMES = ("postgres_data", "redis_data", "qdrant_data")
FILES = (
    "moiraweave.yaml",
    "docker-compose.yml",
    ".env",
    ".moiraweave/workloads",
    ".moiraweave/artifacts",
)
PARTS = ("workspace.tar.gz", *(f"{key}.tar.gz" for key in VOLUMES))


def _docker(*args: str, root: Path | None = None) -> str:
    return subprocess.check_output(["docker", *args], cwd=root, text=True).strip()


def _project(root: Path, *, restoring: bool) -> str:
    config = load_moiraweave_config(root)
    if (str(config.workloads_dir), str(config.artifacts_dir)) != FILES[-2:]:
        raise ValueError(
            "Only standard local workload and artifact directories are supported."
        )
    spec = json.loads(
        _docker(
            "compose",
            "-f",
            "docker-compose.yml",
            "config",
            "--format",
            "json",
            root=root,
        )
    )
    name = str(spec["name"])
    volumes = spec.get("volumes", {})
    if set(volumes) != set(VOLUMES) or any(
        volumes[k] != {"name": f"{name}_{k}"} for k in VOLUMES
    ):
        raise ValueError("Only default Compose volumes are supported.")
    if _docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={name}"):
        raise ValueError(
            f"Compose project {name} has containers. Run moira down first."
        )
    existing = set(_docker("volume", "ls", "-q").splitlines())
    for key in VOLUMES:
        volume = f"{name}_{key}"
        if restoring and volume in existing:
            raise ValueError(
                f"Refusing to overwrite {volume}. Choose a new project name."
            )
        if not restoring:
            if volume not in existing:
                raise ValueError(f"Missing volume {volume}.")
            if _docker("ps", "-q", "--filter", f"volume={volume}"):
                raise ValueError(f"Volume {volume} is in use.")
    return name


def _transfer(volume: str, path: Path, *, restore: bool) -> None:
    mount = f"type=volume,source={volume},target=/data,volume-nocopy"
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        "none",
        "--read-only",
        "--mount",
        mount if restore else mount + ",readonly",
        "--entrypoint",
        "sh",
        "redis:7-alpine",
        "-ec",
    ]
    if restore:
        with path.open("rb") as source:
            subprocess.run(
                [*command, 'cd /data && test -z "$(ls -A)" && tar -xzpf -'],
                stdin=source,
                check=True,
            )
    else:
        with path.open("xb") as target:
            subprocess.run(
                [*command, "cd /data && tar -czf - ."],
                stdin=subprocess.DEVNULL,
                stdout=target,
                check=True,
            )


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _regular(member: tarfile.TarInfo) -> tarfile.TarInfo:
    if Path(member.name).is_absolute() or ".." in Path(member.name).parts:
        raise ValueError(f"Unsafe archive path: {member.name}")
    if not (member.isfile() or member.isdir()):
        raise ValueError(f"Unsupported link or special file: {member.name}")
    return member


def backup(root: Path, output: Path) -> None:
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Choose a backup directory outside the workspace.")
    project = _project(root, restoring=False)
    output.mkdir(mode=0o700)
    try:
        with tarfile.open(output / PARTS[0], "x:gz") as archive:
            for name in FILES:
                archive.add(root / name, arcname=name, filter=_regular)
        for key in VOLUMES:
            _transfer(f"{project}_{key}", output / f"{key}.tar.gz", restore=False)
        manifest = {"version": 1, "sha256": {p: _digest(output / p) for p in PARTS}}
        (output / "manifest.json").write_text(json.dumps(manifest, indent=2))
    except BaseException:
        shutil.rmtree(output)
        raise


def verify(source: Path) -> None:
    manifest = json.loads((source / "manifest.json").read_text())
    if (
        not isinstance(manifest, dict)
        or manifest.get("version") != 1
        or not isinstance(manifest.get("sha256"), dict)
    ):
        raise ValueError("Unsupported backup manifest.")
    for name in PARTS:
        if manifest["sha256"].get(name) != _digest(source / name):
            raise ValueError(f"Checksum mismatch: {name}")


def restore(source: Path, target: Path) -> None:
    verify(source)
    target.mkdir(mode=0o700)
    created: list[str] = []
    owner = uuid.uuid4().hex
    try:
        with tarfile.open(source / PARTS[0], "r:gz") as archive:
            for member in archive:
                _regular(member)
                archive.extract(member, target, filter="data")
        renew_restored_project(target)
        project = _project(target, restoring=True)
        for key in VOLUMES:
            volume = f"{project}_{key}"
            _docker(
                "volume",
                "create",
                "--label",
                f"com.docker.compose.project={project}",
                "--label",
                f"com.docker.compose.volume={key}",
                "--label",
                f"moira.restore={owner}",
                volume,
            )
            # Docker returns success even if another process created the same name.
            label = _docker(
                "volume",
                "inspect",
                "--format",
                '{{index .Labels "moira.restore"}}',
                volume,
            )
            if label != owner:
                raise ValueError(f"Refusing to overwrite {volume}.")
            created.append(volume)
            _transfer(volume, source / f"{key}.tar.gz", restore=True)
    except BaseException:
        for volume in created:
            subprocess.run(["docker", "volume", "rm", volume], check=False)
        shutil.rmtree(target)
        raise
