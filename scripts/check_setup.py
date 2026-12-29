"""Isolated first-run test using a separate loopback port and ephemeral PostgreSQL."""

import os
import subprocess
import sys
import uuid
from pathlib import Path
from shutil import copy, copytree, ignore_patterns

if __name__ == "__main__":
    folder = Path("artifacts") / ("fresh-" + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    for f in [
        Path(".env.example"),
        Path("alembic.ini"),
        Path("init.sql"),
    ]:
        copy(f, folder)
    for directory in ("backend", "scripts", "migrations"):
        copytree(directory, folder / directory, ignore=ignore_patterns("__pycache__"))
    (folder / "compose.yaml").write_text(
        Path("compose.yaml")
        .read_text(encoding="utf-8-sig")
        .replace(
            "- guard-db:/var/lib/postgresql/data",
            "- type: tmpfs\n        target: /var/lib/postgresql/data",
        )
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("PG")
        and k not in ("MIGRATION_PASSWORD", "GROQ_API_KEY", "PYTHONPATH")
    }
    env["PGPORT"] = "55439"

    def run(*args):
        subprocess.run(args, cwd=folder, env=env, check=True)

    docker = ["docker", "compose", "-p", folder.name]
    run(sys.executable, "-m", "scripts.bootstrap")
    try:
        run(*docker, "up", "-d", "--wait", "--pull", "never")
        run(sys.executable, "-m", "alembic", "upgrade", "head")
        run(sys.executable, "-m", "scripts.provision")
        run(
            sys.executable,
            "-c",
            "from backend.main import health;assert health()['database'];print(health())",
        )
    finally:
        run(*docker, "down")
