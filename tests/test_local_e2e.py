"""Optional local Docker onboarding E2E tests.

These tests are intentionally opt-in because they start Docker Compose services.
Run with ``MOIRAWEAVE_LOCAL_E2E=1 uv run pytest tests/test_local_e2e.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest


def _image_available(image: str, env: dict[str, str]) -> bool:
    local = subprocess.run(
        ["docker", "image", "inspect", image],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if local.returncode == 0:
        return True
    remote = subprocess.run(
        ["docker", "manifest", "inspect", image],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return remote.returncode == 0


def _run_moira(
    workspace: Path,
    env: dict[str, str],
    args: list[str],
    *,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "uv",
            "run",
            "--frozen",
            "--project",
            str(Path(__file__).resolve().parents[1]),
            "moira",
            *args,
        ],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@pytest.mark.integration
def test_moira_up_demo_agent_chat_fresh_workspace(tmp_path: Path) -> None:
    """A fresh workspace can start and complete the first demo-agent chat."""
    if os.getenv("MOIRAWEAVE_LOCAL_E2E") != "1":
        pytest.skip("set MOIRAWEAVE_LOCAL_E2E=1 to run the Docker onboarding E2E")

    workspace = tmp_path / "workspace"
    env = {
        **os.environ,
        "COMPOSE_PROJECT_NAME": f"moira-e2e-{os.getpid()}",
        "MOIRAWEAVE_UI_PORT": "3100",
        "API_GATEWAY_PORT": "8100",
        "POSTGRES_PORT": "55432",
        "REDIS_PORT": "56379",
        "QDRANT_PORT": "56333",
    }
    original = workspace
    original_env = env
    restored = tmp_path / "restored"
    restore_env = {**env, "COMPOSE_PROJECT_NAME": f"moira-restored-{os.getpid()}"}
    required_images = [
        env.get(
            "MOIRAWEAVE_API_GATEWAY_IMAGE",
            "ghcr.io/moiraweave-labs/moiraweave/api-gateway:latest",
        ),
        env.get(
            "MOIRAWEAVE_WORKER_IMAGE",
            "ghcr.io/moiraweave-labs/moiraweave/worker:latest",
        ),
        env.get("MOIRAWEAVE_UI_IMAGE", "ghcr.io/moiraweave-labs/moiraweave-ui:latest"),
        "postgres:16-alpine",
        "redis:7-alpine",
        "qdrant/qdrant:v1.9.2",
        "python:3.13-slim",
    ]
    missing_images = [
        image for image in required_images if not _image_available(image, env)
    ]
    if missing_images:
        pytest.fail(
            "required onboarding images are not locally available or pullable: "
            + ", ".join(missing_images)
        )

    setup = _run_moira(
        tmp_path, env, ["setup", str(workspace), "--defaults"], timeout=30
    )
    assert setup.returncode == 0, setup.stdout + setup.stderr
    for key in (
        "API_GATEWAY_PORT",
        "MOIRAWEAVE_UI_PORT",
        "POSTGRES_PORT",
        "REDIS_PORT",
        "QDRANT_PORT",
    ):
        env.pop(key)
        restore_env.pop(key)
    try:
        up = _run_moira(
            workspace,
            env,
            ["up"],
            timeout=300,
        )
        assert up.returncode == 0, up.stdout + up.stderr

        network = f"{env['COMPOSE_PROJECT_NAME']}_moiraweave-net"
        details = subprocess.check_output(
            ["docker", "network", "inspect", network], env=env, text=True
        )
        members = json.loads(details)[0]["Containers"].values()
        names = {member["Name"] for member in members}
        for service in ("worker", "api-gateway", "demo-agent"):
            assert f"{env['COMPOSE_PROJECT_NAME']}-{service}-1" in names

        chat = _run_moira(
            workspace,
            env,
            [
                "agent",
                "chat",
                "demo-agent",
                "hello from e2e",
                "--watch",
            ],
            timeout=180,
        )
        assert chat.returncode == 0, chat.stdout + chat.stderr
        assert "Demo agent received" in chat.stdout
        assert "demo-reply.json" in chat.stdout

        runs = _run_moira(
            workspace,
            env,
            [
                "run",
                "list",
                "--workload",
                "demo-agent",
                "--limit",
                "1",
            ],
            timeout=30,
        )
        assert runs.returncode == 0, runs.stdout + runs.stderr
        run_items = json.loads(runs.stdout)
        assert run_items, runs.stdout
        run_id = run_items[0]["run_id"]

        for command in ("down", "up", "restart"):
            result = _run_moira(workspace, env, [command], timeout=240)
            assert result.returncode == 0, result.stdout + result.stderr
            if command == "down":
                remaining = subprocess.check_output(
                    [
                        "docker",
                        "ps",
                        "-aq",
                        "--filter",
                        f"label=com.docker.compose.project={env['COMPOSE_PROJECT_NAME']}",
                    ],
                    text=True,
                    env=env,
                )
                assert not remaining.strip(), remaining

        upgrade = _run_moira(workspace, env, ["upgrade", "--no-pull"], timeout=240)
        assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr

        snapshot = str(tmp_path / "snapshot")
        for args in (
            ["down"],
            ["backup", snapshot],
            ["restore", snapshot, "--verify-only"],
        ):
            result = _run_moira(workspace, env, args, timeout=120)
            assert result.returncode == 0, result.stdout + result.stderr
        restore = _run_moira(
            workspace, restore_env, ["restore", snapshot, str(restored)], timeout=120
        )
        assert restore.returncode == 0, restore.stdout + restore.stderr
        workspace, env = restored, restore_env
        recovered = _run_moira(workspace, env, ["up"], timeout=240)
        assert recovered.returncode == 0, recovered.stdout + recovered.stderr

        events = _run_moira(
            workspace,
            env,
            ["run", "events", run_id],
            timeout=30,
        )
        assert events.returncode == 0, events.stdout + events.stderr
        assert "executor.agent" in events.stdout

        artifacts = _run_moira(
            workspace,
            env,
            ["run", "artifacts", run_id],
            timeout=30,
        )
        assert artifacts.returncode == 0, artifacts.stdout + artifacts.stderr
        assert "demo-reply.json" in artifacts.stdout
    finally:
        for workspace, env in ((restored, restore_env), (original, original_env)):
            if not (workspace / "docker-compose.yml").is_file():
                continue
            subprocess.run(
                ["docker", "compose", "down", "--volumes", "--remove-orphans"],
                cwd=workspace,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
