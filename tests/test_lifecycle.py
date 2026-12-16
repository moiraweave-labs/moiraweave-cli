"""Local stack lifecycle safeguards."""

import json
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from moira_cli import main


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "moiraweave.yaml").write_text("{}")
    (tmp_path / "docker-compose.yml").write_text("services: {}")
    deploy = tmp_path / ".moiraweave" / "deploy"
    deploy.mkdir(parents=True)
    (deploy / "docker-compose.workloads.yml").write_text("services: {}")
    return tmp_path


@pytest.mark.parametrize("command", ["down", "restart", "upgrade"])
def test_unrelated_compose_is_untouched(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docker-compose.yml").touch()
    monkeypatch.setattr(
        main, "_run_command", lambda *a, **k: pytest.fail("unexpected Docker call")
    )
    result = CliRunner().invoke(main.app, [command])
    assert result.exit_code == 1
    assert "Not in a MoiraWeave workspace" in result.output


@pytest.mark.parametrize("scenario", ["offline", "pull-error", "success"])
def test_upgrade(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    commands = []

    def run(command: list[str], cwd: Path) -> str:
        assert cwd == workspace
        commands.append(command[6:])
        if command[6] == "pull" and scenario == "pull-error":
            raise typer.Exit(1)
        return "" if scenario == "offline" else "redis\npostgres\nqdrant"

    monkeypatch.setattr(main, "_run_command", run)
    monkeypatch.setattr(main, "_wait_for_local_stack", lambda *_: 3000)
    result = CliRunner().invoke(main.app, ["upgrade"])
    assert result.exit_code == (0 if scenario == "success" else 1)
    expected = [["ps", "--services", "--status", "running"]]
    services = ["api-gateway", "worker", "ui"]
    if scenario != "offline":
        expected.append(["pull", *services])
    if scenario == "success":
        expected.append(["stop", *services])
        expected.append(
            ["up", "-d", "--no-deps", "--pull", "never", "--no-build", *services]
        )
    assert commands == expected


def test_gateway_override(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_GATEWAY_PORT", raising=False)
    (workspace / ".env").write_text("API_GATEWAY_PORT=8123\n")
    assert main._local_api_url(workspace, None) == "http://localhost:8123"
    monkeypatch.setenv("API_GATEWAY_PORT", "8124")
    assert main._local_api_url(workspace, None) == "http://localhost:8124"
    assert main._local_api_url(workspace, "http://gateway") == "http://gateway"


@pytest.mark.parametrize("missing", [True, False])
def test_local_upgrade_checks_all_images_before_stopping(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, missing: bool
) -> None:
    services = ["api-gateway", "worker", "ui"]
    actions = []

    def run(command: list[str], cwd: Path) -> str:
        assert cwd == workspace
        if command[1:3] == ["image", "inspect"]:
            actions.append(command[-1])
            if missing and command[-1] == "ui:local":
                raise typer.Exit(1)
            return "sha256:example"
        actions.append(command[6])
        if command[6] == "config":
            return json.dumps(
                {"services": {s: {"image": s + ":local"} for s in services}}
            )
        if command[6] == "up":
            assert command[7:] == [
                "-d",
                "--no-deps",
                "--pull",
                "never",
                "--no-build",
                *services,
            ]
        return "redis\npostgres\nqdrant"

    monkeypatch.setattr(main, "_run_command", run)
    monkeypatch.setattr(main, "_wait_for_local_stack", lambda *_: 3000)
    result = CliRunner().invoke(main.app, ["upgrade", "--no-pull"])
    assert result.exit_code == int(missing)
    assert actions == [
        "ps",
        "config",
        "api-gateway:local",
        "worker:local",
        "ui:local",
    ] + ([] if missing else ["stop", "up"])
