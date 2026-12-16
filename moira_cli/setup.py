"""Plan a new local workspace before creating any files."""

import os
import socket
from pathlib import Path
from urllib.parse import urlparse

import typer

from moira_cli import embeddings
from moira_cli.handlers.project import ProjectHandler

PLATFORM_PORTS = {
    "api-gateway": ("API_GATEWAY_PORT", 8000),
    "ui": ("MOIRAWEAVE_UI_PORT", 3000),
    "postgres": ("POSTGRES_PORT", 5432),
    "redis": ("REDIS_PORT", 6379),
    "qdrant": ("QDRANT_PORT", 6333),
}


def _available(port: int) -> bool:
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def plan_ports(defaults: bool) -> dict[str, int]:
    ports: dict[str, int] = {}
    for service, (key, standard) in PLATFORM_PORTS.items():
        override = os.environ.get(key)
        if override:
            port = int(override)
            if not 1 <= port <= 65535 or port in ports.values() or not _available(port):
                raise ValueError(
                    f"{key} is invalid or unavailable. Change or unset it."
                )
        else:
            port = next(
                (
                    p
                    for p in range(standard, standard + 100)
                    if p not in ports.values() and _available(p)
                ),
                0,
            )
            if not port:
                raise ValueError(f"No free port for {service}. Set {key} explicitly.")
            if not defaults and service in {"api-gateway", "ui"}:
                port = typer.prompt(f"{service} port", default=port, type=int)
                if (
                    not 1 <= port <= 65535
                    or port in ports.values()
                    or not _available(port)
                ):
                    raise ValueError(f"Port {port} is invalid or unavailable.")
        ports[key] = port
    return ports


def validate_endpoint(endpoint: str) -> None:
    url = urlparse(endpoint)
    if (
        url.scheme not in {"https", "http"}
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
        or url.port == 0
        or any(c.isspace() for c in endpoint)
    ):
        raise ValueError(
            "Use an HTTP(S) agent base URL without credentials, query or fragment."
        )


def initialize(root: Path, ports: dict[str, int], *, semantic: bool = False) -> None:
    root.mkdir(mode=0o700)
    ProjectHandler(repo_root=root).init_workspace()
    env = root / ".env"
    env.chmod(0o600)
    lines = env.read_text().splitlines()
    for i, line in enumerate(lines):
        key = line.partition("=")[0]
        if semantic and key == "EMBEDDING_MODEL":
            lines[i] = f"EMBEDDING_MODEL={embeddings.MODEL}"
        if key in ports:
            lines[i] = f"{key}={ports[key]}"
    env.write_text("\n".join(lines) + "\n")
