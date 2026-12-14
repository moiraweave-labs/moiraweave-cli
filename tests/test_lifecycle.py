"""Local stack lifecycle safeguards."""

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
        expected.append(["up", "-d", "--no-deps", *services])
    assert commands == expected


def test_gateway_override(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_GATEWAY_PORT", raising=False)
    (workspace / ".env").write_text("API_GATEWAY_PORT=8123\n")
    assert main._local_api_url(workspace, None) == "http://localhost:8123"
    monkeypatch.setenv("API_GATEWAY_PORT", "8124")
    assert main._local_api_url(workspace, None) == "http://localhost:8124"
    assert main._local_api_url(workspace, "http://gateway") == "http://gateway"
