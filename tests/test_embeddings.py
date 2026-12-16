"""Opt-in local embeddings and cache lifecycle."""

import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from moira_cli import embeddings, main
from moira_cli.io import read_env


def test_semantic_setup_and_first_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    root = tmp_path / "workspace"
    result = CliRunner().invoke(
        main.app, ["setup", str(root), "--defaults", "--semantic"]
    )
    assert result.exit_code == 0, result.output
    assert read_env(root)["EMBEDDING_MODEL"] == embeddings.MODEL
    assert not (root / embeddings.CACHE).exists()
    compose = main._render_local_workload_compose([], root)
    gateway = compose["services"]["api-gateway"]
    assert gateway["environment"]["HF_HUB_OFFLINE"] == "1"
    assert gateway["volumes"] == [f"./{embeddings.CACHE}:/tmp/fastembed:ro"]
    config = {"services": {"api-gateway": {"image": "my-gateway:local"}}}
    monkeypatch.setattr(main, "_run_command", Mock(return_value=json.dumps(config)))
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    main._prepare_embeddings(root, compose)
    main._prepare_embeddings(root, compose)
    run.assert_called_once()
    cmd = run.call_args.args[0]
    assert "my-gateway:local" in cmd and "--rm" in cmd
    assert ".env" not in str(cmd)
    assert (root / embeddings.CACHE / ".ready").is_file()
    monkeypatch.setenv("EMBEDDING_MODEL", "")
    assert not main._render_local_workload_compose([], root)["services"]


def test_failed_download_is_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock(side_effect=[subprocess.CalledProcessError(1, ["docker"]), None])
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        embeddings.prepare(tmp_path, "local")
    assert not (tmp_path / embeddings.CACHE).exists()
    embeddings.prepare(tmp_path, "local")
    assert (tmp_path / embeddings.CACHE / ".ready").exists()
