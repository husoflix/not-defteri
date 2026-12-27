from __future__ import annotations

import asyncio
import sqlite3
from abc import ABC, abstractmethod
from typing import Any, Sequence
import httpx

from app import config


class DatabaseError(RuntimeError):
    """Raised when a database query or transaction fails."""


class DatabaseConfigError(DatabaseError):
    """Raised when required database configuration is missing in production."""


def _encode_hrana_arg(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    return {"type": "text", "value": str(value)}


def _decode_hrana_cell(cell: dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null" or ctype is None:
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return cell.get("base64", "")
    return cell.get("value")


def _to_hrana_http_url(raw_url: str) -> str:
    url = raw_url.strip().rstrip("/")
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    elif url.startswith("http://") or url.startswith("https://"):
        pass
    else:
        raise ValueError(f"Unsupported Turso URL scheme: {raw_url}")
    if not url.endswith("/v2/pipeline"):
        url = f"{url}/v2/pipeline"
    return url


class Database(ABC):
    @property
    @abstractmethod
    def db_mode(self) -> str:
        """Return database backend identifier (e.g. 'turso', 'sqlite_memory')."""

    @abstractmethod
    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Execute a single SQL statement and return affected row count."""

    @abstractmethod
    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        """Execute a query and return the first row as a dict, or None."""

    @abstractmethod
    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        """Execute a query and return all rows as a list of dicts."""

    @abstractmethod
    async def execute_batch(self, statements: Sequence[str]) -> None:
        """Execute multiple DDL/SQL statements in a single batch/pipeline."""

    @abstractmethod
    async def execute_tx(self, statements: Sequence[tuple[str, Sequence[Any]]]) -> None:
        """Execute multiple SQL statements atomically in a single transaction."""

    @abstractmethod
    async def close(self) -> None:
        """Close underlying connections."""


class TursoHTTPDatabase(Database):
    """Async Turso / libSQL adapter using Hrana over HTTP v2 pipeline."""

    def __init__(self, database_url: str, auth_token: str) -> None:
        self.pipeline_url = _to_hrana_http_url(database_url)
        self.auth_token = auth_token
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None

    @property
    def db_mode(self) -> str:
        return "turso"

    def _get_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._client_loop is not loop:
            self._client = httpx.AsyncClient(
                timeout=20.0,
                headers={
                    "Authorization": f"Bearer {self.auth_token}",
                    "Content-Type": "application/json",
                },
            )
            self._client_loop = loop
        return self._client

    async def _run_pipeline(
        self,
        requests: list[dict[str, Any]],
        *,
        retry_on_transport: bool = False,
    ) -> list[dict[str, Any]]:
        attempts = 2 if retry_on_transport else 1
        resp: httpx.Response | None = None
        for attempt in range(attempts):
            try:
                client = self._get_client()
                resp = await client.post(self.pipeline_url, json={"requests": requests})
                break
            except httpx.TransportError as exc:
                if attempt + 1 < attempts:
                    self._client = None
                    self._client_loop = None
                    continue
                raise DatabaseError(f"Turso HTTP request failed: {exc}") from exc
            except httpx.HTTPError as exc:
                raise DatabaseError(f"Turso HTTP request failed: {exc}") from exc

        assert resp is not None
        if resp.status_code >= 400:
            raise DatabaseError(f"Turso HTTP error {resp.status_code}: {resp.text[:300]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise DatabaseError(f"Invalid JSON from Turso: {exc}") from exc

        results = data.get("results")
        if not isinstance(results, list):
            raise DatabaseError("Unexpected Turso response format: missing results list")

        for idx, item in enumerate(results):
            if item.get("type") == "error":
                err = item.get("error", {})
                msg = err.get("message", str(err))
                raise DatabaseError(f"Turso SQL error on statement {idx}: {msg}")

        return results

    @staticmethod
    def _build_stmt(sql: str, params: Sequence[Any]) -> dict[str, Any]:
        stmt: dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [_encode_hrana_arg(p) for p in params]
        return stmt

    @staticmethod
    def _rows_from_result(result: dict[str, Any]) -> list[dict[str, Any]]:
        exec_res = result.get("response", {}).get("result", {})
        cols = [col.get("name", f"col_{i}") for i, col in enumerate(exec_res.get("cols", []))]
        rows_out: list[dict[str, Any]] = []
        for raw_row in exec_res.get("rows", []):
            row = {cols[i]: _decode_hrana_cell(raw_row[i]) for i in range(len(cols))}
            rows_out.append(row)
        return rows_out

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        reqs = [
            {"type": "execute", "stmt": self._build_stmt(sql, params)},
            {"type": "close"},
        ]
        results = await self._run_pipeline(reqs)
        exec_res = results[0].get("response", {}).get("result", {})
        return int(exec_res.get("affected_row_count", 0))

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        rows = await self.fetchall(sql, params)
        return rows[0] if rows else None

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        reqs = [
            {"type": "execute", "stmt": self._build_stmt(sql, params)},
            {"type": "close"},
        ]
        results = await self._run_pipeline(reqs, retry_on_transport=True)
        return self._rows_from_result(results[0])

    async def execute_batch(self, statements: Sequence[str]) -> None:
        cleaned = [s.strip() for s in statements if s and s.strip()]
        if not cleaned:
            return
        reqs: list[dict[str, Any]] = [{"type": "execute", "stmt": {"sql": sql}} for sql in cleaned]
        reqs.append({"type": "close"})
        await self._run_pipeline(reqs)

    async def execute_tx(self, statements: Sequence[tuple[str, Sequence[Any]]]) -> None:
        if not statements:
            return
        reqs: list[dict[str, Any]] = [
            {"type": "execute", "stmt": {"sql": "BEGIN"}},
        ]
        for sql, params in statements:
            reqs.append({"type": "execute", "stmt": self._build_stmt(sql, params)})
        reqs.append({"type": "execute", "stmt": {"sql": "COMMIT"}})
        reqs.append({"type": "close"})
        await self._run_pipeline(reqs)

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            try:
                loop = asyncio.get_running_loop()
                if self._client_loop is loop:
                    await self._client.aclose()
            except RuntimeError:
                pass
        self._client = None
        self._client_loop = None


class LocalSQLiteDatabase(Database):
    """Local SQLite adapter used for isolated tests and local development."""

    def __init__(self, path: str = ":memory:") -> None:
        if path.startswith("file:"):
            path = path[len("file:"):]
        self.path = path
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._lock = asyncio.Lock()

    @property
    def db_mode(self) -> str:
        return "sqlite_memory" if self.path == ":memory:" else "sqlite_file"

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        async with self._lock:
            def _run() -> int:
                cur = self._conn.execute(sql, tuple(params))
                self._conn.commit()
                return cur.rowcount if cur.rowcount != -1 else 0
            try:
                return await asyncio.to_thread(_run)
            except sqlite3.Error as exc:
                raise DatabaseError(f"SQLite error: {exc}") from exc

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        rows = await self.fetchall(sql, params)
        return rows[0] if rows else None

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        async with self._lock:
            def _run() -> list[dict[str, Any]]:
                cur = self._conn.execute(sql, tuple(params))
                return [dict(r) for r in cur.fetchall()]
            try:
                return await asyncio.to_thread(_run)
            except sqlite3.Error as exc:
                raise DatabaseError(f"SQLite error: {exc}") from exc

    async def execute_batch(self, statements: Sequence[str]) -> None:
        cleaned = [s.strip() for s in statements if s and s.strip()]
        if not cleaned:
            return
        async with self._lock:
            def _run() -> None:
                for sql in cleaned:
                    self._conn.execute(sql)
                self._conn.commit()
            try:
                await asyncio.to_thread(_run)
            except sqlite3.Error as exc:
                raise DatabaseError(f"SQLite batch error: {exc}") from exc

    async def execute_tx(self, statements: Sequence[tuple[str, Sequence[Any]]]) -> None:
        if not statements:
            return
        async with self._lock:
            def _run() -> None:
                try:
                    self._conn.execute("BEGIN")
                    for sql, params in statements:
                        self._conn.execute(sql, tuple(params))
                    self._conn.execute("COMMIT")
                except Exception:
                    try:
                        self._conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
            try:
                await asyncio.to_thread(_run)
            except sqlite3.Error as exc:
                raise DatabaseError(f"SQLite transaction error: {exc}") from exc

    async def close(self) -> None:
        async with self._lock:
            await asyncio.to_thread(self._conn.close)


def create_database(url: str | None = None, auth_token: str | None = None) -> Database:
    db_url = (url if url is not None else config.TURSO_DATABASE_URL).strip()
    token = (auth_token if auth_token is not None else config.TURSO_AUTH_TOKEN).strip()
    if url is None and config.IS_PRODUCTION and not config.ALLOW_EPHEMERAL_DB:
        if (
            not db_url
            or not (
                db_url.startswith("libsql://")
                or db_url.startswith("https://")
                or db_url.startswith("http://")
            )
            or not token
        ):
            raise DatabaseConfigError(
                "TURSO_DATABASE_URL ve TURSO_AUTH_TOKEN ortam değişkenleri sunucuda tanımlı olmalıdır."
            )
    if db_url.startswith("libsql://") or db_url.startswith("https://") or db_url.startswith("http://"):
        if not token:
            raise DatabaseConfigError("TURSO_AUTH_TOKEN is required for Turso HTTP connection")
        return TursoHTTPDatabase(db_url, token)
    if db_url in ("", ":memory:") or db_url.startswith("file:"):
        return LocalSQLiteDatabase(db_url or ":memory:")
    return LocalSQLiteDatabase(db_url)
