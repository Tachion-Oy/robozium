"""Run one analytical statement against a projection of the Librarian archive."""

import json
import sqlite3
import stat
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from time import monotonic
from uuid import uuid4

from roboz.models import Empty, Message
from roboz.tooling.decorators import factory

from .context import AnalyticsContext
from .database.connection import evaluation_sources, identifier

MAX_BYTES = 2 * 1024 * 1024
TOO_LARGE = "Narrow or aggregate the query to at most 5,000 rows and 2 MiB."
FUNCTIONS = frozenset("""
    abs avg ceil ceiling char coalesce concat concat_ws count cume_dist date datetime
    dense_rank exp first_value floor format glob group_concat hex ifnull iif instr
    julianday lag last_value lead length like ln log log10 lower ltrim max min mod
    nth_value ntile nullif percent_rank pow power printf rank replace round row_number
    rtrim sign sqrt strftime string_agg substr substring sum time timediff total trim
    typeof unicode unixepoch upper
""".split())


@dataclass(frozen=True)
class Snapshot:
    result_id: str
    data: str


@dataclass
class EvaluationsContext:
    analytics: AnalyticsContext
    latest: Snapshot | None = None


class Query(Empty):
    sql: str | None = None


class QueryResult(Empty):
    sources: dict[str, list[str]] | None = None
    result_id: str | None = None
    columns: list[str] | None = None
    row_count: int | None = None
    preview: list[tuple[str | int | float | None, ...]] | None = None
    error: str | None = None


def _authorize(
    sources: set[str],
    action: int, table: str | None, column: str | None, database: str | None,
    source: str | None,
) -> int:
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and column in FUNCTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and table in sources:
        if database == "temp" or (database is None and column == ""):
            return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _read(ctx: AnalyticsContext, sql: str | None) -> tuple[Snapshot | None, QueryResult]:
    path = ctx.tool_data_dir / "conversation_analytics" / "conversations.sqlite3"
    if path.parent.is_symlink():
        raise ValueError("Invalid analytics folder.")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Invalid analytics database.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        deadline = monotonic() + 30

        def interrupted() -> bool:
            ctx.check_stop()
            return monotonic() > deadline

        db.set_progress_handler(interrupted, 10000)
        queried_at = datetime.now(UTC).isoformat()
        db.execute("BEGIN")
        sources: dict[str, list[str]] = {}
        for name, kind, definition in evaluation_sources():
            if not db.execute(
                "SELECT 1 FROM sqlite_schema WHERE name=? AND type=? AND sql=?",
                (name, kind, definition),
            ).fetchone():
                continue
            quoted = identifier(name)
            cursor = db.execute(f"SELECT * FROM main.{quoted} LIMIT 0")
            sources[name] = [column[0] for column in cursor.description]
        if not sources:
            raise ValueError("No current evaluation tables or views. Update the analytics archive.")
        if sql is None:
            return None, QueryResult(sources=sources)
        for name in sources:
            quoted = identifier(name)
            db.execute(f"CREATE TEMP TABLE {quoted} AS SELECT * FROM main.{quoted}")
        db.execute("COMMIT")
        db.execute("PRAGMA query_only = ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES)
        db.set_authorizer(partial(_authorize, set(sources)))
        cursor = db.execute(sql)
        if not cursor.description:
            raise ValueError("Provide one SELECT query.")
        columns = [field[0] for field in cursor.description]
        metadata = {"sql": sql, "queried_at": queried_at, "columns": columns}
        header = json.dumps(metadata, ensure_ascii=False)[:-1] + ',"rows":['
        size = len(header.encode()) + 2
        if size > MAX_BYTES:
            raise ValueError(TOO_LARGE)
        rows = []
        preview = []
        for row in cursor:
            encoded = json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            size += len(encoded.encode()) + bool(rows)
            if len(rows) == 5000 or size > MAX_BYTES:
                raise ValueError(TOO_LARGE)
            rows.append(encoded)
            if len(preview) < 20:
                preview.append(row)
        snapshot = Snapshot(uuid4().hex, header + ",".join(rows) + "]}")
        return snapshot, QueryResult(
            result_id=snapshot.result_id, columns=columns, row_count=len(rows), preview=preview
        )


@factory
def query_evaluations(input: Query, messages: list[Message], ctx: EvaluationsContext) -> QueryResult:
    """Omit sql to list available evaluation tables, views and columns without replacing
    the saved result. Run one SQLite SELECT over those sources to preview up to 20 rows and retain
    the complete latest successful result for plot_evaluations in this run.
    """
    ctx.analytics.check_stop()
    try:
        snapshot, result = _read(ctx.analytics, input.sql)
    except FileNotFoundError:
        return QueryResult(error="Evaluation database is missing.")
    except sqlite3.DataError:
        return QueryResult(error=TOO_LARGE)
    except (sqlite3.Error, OSError, ValueError, TypeError) as error:
        ctx.analytics.check_stop()
        return QueryResult(error=f"Evaluation query failed: {error}")
    if snapshot is not None:
        ctx.latest = snapshot
    return result
