"""Guided workspace creation and gateway discovery."""

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from moira_cli import main
from moira_cli import setup as onboarding
from moira_cli.io import read_env


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    for key, _ in onboarding.PLATFORM_PORTS.values():
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(onboarding, "_available", lambda port: port not in {8000, 5432})
    return tmp_path / "example"


def test_defaults(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = CliRunner().invoke(main.app, ["setup", "example", "--defaults"])
    assert result.exit_code == 0, result.output
    assert (root / ".moiraweave/workloads/demo-agent/workload.yaml").exists()
    assert (root / ".env").stat().st_mode & 0o077 == 0
    values = read_env(root)
    assert values["API_GATEWAY_PORT"] == "8001"
    assert values["POSTGRES_PORT"] == "5433"
    monkeypatch.chdir(root / ".moiraweave")
    urls = []

    def report(**kwargs: str) -> dict:
        urls.append(kwargs["api_url"])
        return {"checks": []}

    monkeypatch.setattr(main, "_doctor_report", report)
    for args in ([], ["--api-url", "http://localhost:8000"]):
        result = CliRunner().invoke(main.app, ["doctor", "--json", *args])
        assert result.exit_code == 0, result.output
    assert urls == ["http://localhost:8001", "http://localhost:8000"]


def test_interactive_external_agent(root: Path) -> None:
    result = CliRunner().invoke(
        main.app,
        ["setup", "example"],
        input="n\nhttps://agent.example.org\n8100\n3200\ny\n",
    )
    assert result.exit_code == 0, result.output
    manifest = yaml.safe_load(
        (root / ".moiraweave/workloads/external-agent/workload.yaml").read_text()
    )
    assert manifest["spec"]["endpoint"] == "https://agent.example.org"
    assert read_env(root)["MOIRAWEAVE_UI_PORT"] == "3200"
    assert read_env(root)["API_GATEWAY_PORT"] == "8100"


def test_cancel_before_writing(root: Path) -> None:
    result = CliRunner().invoke(main.app, ["setup", "example"], input="y\n\n\nn\n")
    assert result.exit_code == 1
    assert not root.exists()


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://user:token@host",
        "ftp://agent",
        "https://agent/?key=secret",
        "http://agent:99999",
    ],
)
def test_invalid_endpoint(root: Path, endpoint: str) -> None:
    result = CliRunner().invoke(
        main.app, ["setup", "example", "--defaults", "--agent-endpoint", endpoint]
    )
    assert result.exit_code == 1
    assert not root.exists()


def test_preserve_directory(root: Path) -> None:
    root.mkdir()
    (root / ".env").write_text("existing")
    result = CliRunner().invoke(main.app, ["setup", "example", "--defaults"])
    assert result.exit_code == 1
    assert (root / ".env").read_text() == "existing"


@pytest.mark.parametrize("port", ["8000", "8001", "99999"])
def test_conflicting_environment(
    root: Path, monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    monkeypatch.setenv("MOIRAWEAVE_UI_PORT", port)
    result = CliRunner().invoke(main.app, ["setup", "example", "--defaults"])
    assert result.exit_code == 1
    assert not root.exists()


def test_same_basename_has_distinct_stable_project_names(root: Path) -> None:
    projects = []
    for parent in ("one", "two"):
        path = root.parent / parent / "Demo Space"
        path.parent.mkdir()
        result = CliRunner().invoke(main.app, ["setup", str(path), "--defaults"])
        assert result.exit_code == 0, result.output
        compose = path / "docker-compose.yml"
        project = yaml.safe_load(compose.read_text())["name"]
        assert project.startswith("mw-demo-space-")
        projects.append(project)
        moved = path.rename(path.parent / "moved")
        assert yaml.safe_load((moved / compose.name).read_text())["name"] == project
    assert projects[0] != projects[1]
