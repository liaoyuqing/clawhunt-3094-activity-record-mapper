"""Engine helpers; the connection string always comes from the environment."""

from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def make_engine(dsn: str | None = None, *, schema: str | None = None) -> Engine:
    """Build an engine.

    When a schema is given it is pinned through libpq's search_path, so every
    table in the models resolves inside that one-off schema.
    """

    url = dsn or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    connect_args: dict[str, str] = {}
    if schema:
        connect_args["options"] = f"-csearch_path={schema}"
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)
