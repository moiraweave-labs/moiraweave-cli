"""Prepare the optional multilingual encoder outside the running gateway."""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CACHE = ".moiraweave/models/minilm-l12-v2"
MOUNT = "/tmp/fastembed"


def gateway_override() -> dict[str, Any]:
    # Relative paths in a Compose override resolve against docker-compose.yml.
    return {
        "volumes": [f"./{CACHE}:{MOUNT}:ro"],
        "environment": {
            "HF_HUB_OFFLINE": "1",
            "FASTEMBED_CACHE_PATH": MOUNT,
            "EMBEDDING_MODEL": MODEL,
        },
    }


def prepare(root: Path, image: str) -> None:
    cache = root / CACHE
    if (cache / ".ready").is_file():
        return
    cache.parent.mkdir(parents=True, exist_ok=True)
    if cache.exists() and any(cache.iterdir()):
        raise ValueError(f"Incomplete model cache at {cache}. Move it aside and retry.")
    # Do not expose workspace secrets or documents to the download process.
    with tempfile.TemporaryDirectory(dir=cache.parent) as tmp:
        staging = Path(tmp)
        command = ["docker", "run", "--rm"]
        if hasattr(os, "getuid"):
            command.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
        command.extend(
            [
                "-e",
                "HOME=/tmp",
                "-e",
                f"FASTEMBED_CACHE_PATH={MOUNT}",
                "-e",
                "HF_HUB_DISABLE_XET=1",
                "-v",
                f"{staging}:{MOUNT}",
                "--entrypoint",
                "python",
                image,
                "-c",
                "from fastembed import TextEmbedding; import sys; "
                "next(TextEmbedding(sys.argv[1], threads=2).query_embed('hola'))",
                MODEL,
            ]
        )
        subprocess.run(command, check=True, timeout=600)
        # The gateway runs as a different, unprivileged user.
        for path in staging.rglob("*"):
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() else 0o644)
        (staging / ".ready").touch()
        staging.chmod(0o755)
        staging.replace(cache)
