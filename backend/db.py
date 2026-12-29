import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Connection

load_dotenv(".env", encoding="utf-8-sig")


def database(migrate=False):
    password = os.getenv("PGPASSWORD")
    if migrate:
        password = (
            os.getenv("MIGRATION_PASSWORD")
            or (
                Path("private/migration").read_text().strip()
                if Path("private/migration").exists()
                else None
            )
            or (
                Path(os.environ["LOCALAPPDATA"])
                / "ProManageDev/private/replyguard.migration"
            )
            .read_text()
            .strip()
        )
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            "replyguard_migrate" if migrate else "replyguard_app",
            password,
            os.getenv("PGHOST", "127.0.0.1"),
            int(os.getenv("PGPORT", "55432")),
            "replyguard",
        ),
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 4},
    )


engine = database()


def query(c: Connection, sql: str, **params):
    return c.execute(
        text(sql),
        {
            k: json.dumps(v, allow_nan=False) if isinstance(v, (dict, list)) else v
            for k, v in params.items()
        },
    )


def rows(c, sql, **kw):
    return query(c, sql, **kw).mappings().all()


def one(c, sql, **kw):
    return query(c, sql, **kw).mappings().first()


def lock(c, key):
    query(c, "select pg_advisory_xact_lock(hashtextextended(:key,0))", key=key)
