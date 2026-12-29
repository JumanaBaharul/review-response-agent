"""Generate local secrets for a new standalone installation only."""

import secrets
from pathlib import Path

if __name__ == "__main__":
    folder = Path("private")
    folder.mkdir(exist_ok=True)
    if Path(".env").exists() or any(folder.iterdir()):
        raise SystemExit(
            "Existing settings or private files found. Refusing to overwrite."
        )
    for key in ("admin", "app", "migration"):
        (folder / key).write_text(secrets.token_hex(32))
    with Path(".env").open("x") as f:
        f.write(
            Path(".env.example")
            .read_text()
            .replace("PGPASSWORD=", "PGPASSWORD=" + (folder / "app").read_text())
            .replace(
                "REPLYGUARD_SERVICE_TOKEN=",
                "REPLYGUARD_SERVICE_TOKEN=" + secrets.token_hex(32),
            )
        )
