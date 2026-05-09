"""Oracle DB pool helpers."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Generator

import oracledb
from dotenv import load_dotenv

load_dotenv()

oracledb.defaults.fetch_lobs = False

_pool: oracledb.ConnectionPool | None = None


def get_settings() -> dict[str, str]:
    """Return DB settings (without password)."""
    sid = os.getenv("ORACLE_SID", "")
    service_name = os.getenv("ORACLE_SERVICE_NAME", "XEPDB1")
    return {
        "host": os.getenv("ORACLE_HOST", "localhost"),
        "port": os.getenv("ORACLE_PORT", "1521"),
        "service_name": service_name,
        "sid": sid,
        "connect_mode": "sid" if sid else "service_name",
        "user": os.getenv("ORACLE_USER", ""),
    }


def _build_dsn() -> str:
    """Build Oracle DSN from env vars."""
    host = os.getenv("ORACLE_HOST", "localhost")
    port = int(os.getenv("ORACLE_PORT", "1521"))
    sid = os.getenv("ORACLE_SID", "").strip()
    if sid:
        return oracledb.makedsn(host=host, port=port, sid=sid)

    service_name = os.getenv("ORACLE_SERVICE_NAME", "XEPDB1")
    return oracledb.makedsn(host=host, port=port, service_name=service_name)


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def init_pool() -> None:
    """Initialize shared connection pool."""
    global _pool
    if _pool is not None:
        return

    _pool = oracledb.create_pool(
        user=_required_env("ORACLE_USER"),
        password=_required_env("ORACLE_PASSWORD"),
        dsn=_build_dsn(),
        min=1,
        max=8,
        increment=1,
    )


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def pool_initialized() -> bool:
    return _pool is not None


@contextmanager
def get_connection() -> Generator[oracledb.Connection, None, None]:
    """Yield a pooled connection and release it."""
    if _pool is None:
        raise RuntimeError("Connection pool is not initialized. Call init_pool() first.")

    connection = _pool.acquire()
    try:
        yield connection
    finally:
        _pool.release(connection)
