"""Create an isolated PostgreSQL 17 schema for each build under test."""

import os
import uuid
from contextlib import ExitStack

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture
def new_schema(monkeypatch):
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as admin, ExitStack() as cleanup:
        assert admin.info.server_version // 10000 == 17

        def create():
            name = "test_" + uuid.uuid4().hex
            schema = sql.Identifier(name)
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            cleanup.callback(admin.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
            monkeypatch.setenv("DATABASE_URL", make_conninfo(dsn, options=f"-c search_path={name}"))

        yield create


@pytest.fixture
def db(new_schema):
    new_schema()


@pytest.fixture(autouse=True)
def isolated_refresh_state(tmp_path, monkeypatch):
    monkeypatch.setenv("USGS_REFRESH_STATE_DIR", str(tmp_path / "quota-state"))
