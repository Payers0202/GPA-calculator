"""Course catalog server for GPA Calculator.

A small HTTP API (Python standard library only) that stores the course list
and its ECTS values in SQLite. The desktop app downloads the list from here
on launch and keeps a local cache, so it still works offline.

Run it with:

    python catalog_server.py

Endpoints
---------
GET    /                     API information
GET    /api/health           health, course count and revision
GET    /api/courses          full catalog as JSON (supports ETag / 304)
POST   /api/courses/import   import a CSV catalog, merge or replace (admin key)
PUT    /api/courses/<code>   add or update one course   (admin key)
DELETE /api/courses/<code>   delete one course          (admin key)
GET    /admin                browser admin panel (asks for the admin key)

Set the admin key with ``--admin-key`` or the ``GPA_ADMIN_KEY`` environment
variable. When neither is given a random key is generated and printed once.
The database is seeded from ``assets/course_catalog.csv`` the first time it is
created; later runs keep the stored data.
"""

from __future__ import annotations

import argparse
import csv
import hmac
import io
import json
import math
import os
import secrets
import sqlite3
import sys
import threading
import traceback
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

API_VERSION = 1
MAX_CODE_LENGTH = 24
MAX_NAME_LENGTH = 80
MAX_SUBJECT_LABEL_LENGTH = 90
MAX_ECTS = 30.0
MAX_BODY_BYTES = 64 * 1024
MAX_IMPORT_BYTES = 1024 * 1024
IMPORT_MODES = ("merge", "replace")
CSV_COLUMN_ALIASES = {
    "code": {"code", "course code", "course"},
    "name": {"name", "course name", "title"},
    "ects": {"ects", "ects value", "credits", "credit"},
}
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_DB = "catalog.sqlite3"
ADMIN_KEY_ENV = "GPA_ADMIN_KEY"
DEFAULT_SEED = os.path.join("assets", "course_catalog.csv")

SCHEMA = """
CREATE TABLE IF NOT EXISTS courses (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    ects REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class CatalogValidationError(ValueError):
    """A course field failed validation."""


class ApiError(Exception):
    """An HTTP error with a status code and a user-facing message."""

    def __init__(
        self, status: int, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = headers or {}


# -- validation ---------------------------------------------------------------


def normalise_code(raw: Any) -> str:
    if raw is None or isinstance(raw, (bool, dict, list)):
        raise CatalogValidationError("Course code is required.")
    code = " ".join(str(raw).split()).upper()
    if not code:
        raise CatalogValidationError("Course code is required.")
    if len(code) > MAX_CODE_LENGTH:
        raise CatalogValidationError(
            f"Course code must be {MAX_CODE_LENGTH} characters or fewer."
        )
    return code


def normalise_name(raw: Any) -> str:
    if not isinstance(raw, str):
        raise CatalogValidationError("Course name is required.")
    name = " ".join(raw.split())
    if not name:
        raise CatalogValidationError("Course name is required.")
    if len(name) > MAX_NAME_LENGTH:
        raise CatalogValidationError(
            f"Course name must be {MAX_NAME_LENGTH} characters or fewer."
        )
    return name


def parse_ects(raw: Any) -> float:
    message = f"ECTS must be a number between 0 and {MAX_ECTS:g}."
    if raw is None or isinstance(raw, (bool, dict, list)):
        raise CatalogValidationError(message)
    if isinstance(raw, (int, float)):
        value = float(raw)
    elif isinstance(raw, str):
        text = raw.strip().replace(",", ".")
        if not text:
            raise CatalogValidationError(message)
        try:
            value = float(text)
        except ValueError:
            raise CatalogValidationError(message) from None
    else:
        raise CatalogValidationError(message)
    if not math.isfinite(value) or value < 0 or value > MAX_ECTS:
        raise CatalogValidationError(message)
    if abs(value * 100 - round(value * 100)) > 1e-7:
        raise CatalogValidationError("ECTS can have at most 2 decimal places.")
    return 0.0 if value == 0 else round(value, 2)


def validate_course(code: Any, name: Any, ects: Any) -> tuple[str, str, float]:
    clean_code = normalise_code(code)
    clean_name = normalise_name(name)
    clean_ects = parse_ects(ects)
    if len(f"{clean_code} - {clean_name}") > MAX_SUBJECT_LABEL_LENGTH:
        raise CatalogValidationError(
            "Course code and name must fit in "
            f"{MAX_SUBJECT_LABEL_LENGTH} characters together."
        )
    return clean_code, clean_name, clean_ects


def _csv_header_key(raw: Any) -> str:
    return " ".join(
        str(raw).strip().casefold().replace("_", " ").replace("-", " ").split()
    )


def _csv_delimiter(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            counts = {delimiter: line.count(delimiter) for delimiter in ",;\t"}
            return max(counts, key=counts.get) if any(counts.values()) else ","
    return ","


def decode_catalog_csv(raw: bytes) -> str:
    """Decode an uploaded CSV, accepting UTF-8, UTF-16 and Windows ANSI."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            raise CatalogValidationError(
                "CSV file is not valid UTF-16 text."
            ) from None
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    for encoding in ("cp1254", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CatalogValidationError(
        "CSV file must be UTF-8, UTF-16 or Windows ANSI text."
    )


def parse_catalog_csv(raw: bytes | str) -> dict[str, tuple[str, float]]:
    """Parse and strictly validate an uploaded ``code,name,ects`` CSV.

    Every row is validated before anything is stored; an invalid row rejects
    the whole file with its row number. Headers are case-insensitive, common
    aliases are accepted, and comma, semicolon or tab separators work.
    """
    text = decode_catalog_csv(raw) if isinstance(raw, bytes) else raw
    if not text.strip():
        raise CatalogValidationError("CSV file is empty.")
    reader = csv.reader(
        io.StringIO(text.lstrip("\ufeff")), delimiter=_csv_delimiter(text)
    )
    header: list[str] | None = None
    for row in reader:
        if any(str(cell).strip() for cell in row):
            header = row
            break
    if header is None:
        raise CatalogValidationError("CSV file is empty.")
    columns: dict[str, int] = {}
    for index, label in enumerate(header):
        key = _csv_header_key(label)
        for field_name, aliases in CSV_COLUMN_ALIASES.items():
            if key in aliases and field_name not in columns:
                columns[field_name] = index
    missing = [
        label
        for field_name, label in (
            ("code", "code"),
            ("name", "name"),
            ("ects", "ects"),
        )
        if field_name not in columns
    ]
    if missing:
        raise CatalogValidationError(
            "CSV header must include code, name and ects "
            f"(missing: {', '.join(missing)})."
        )

    courses: dict[str, tuple[str, float]] = {}
    seen_lines: dict[str, int] = {}

    def cell(row: list[str], field_name: str) -> str:
        index = columns[field_name]
        return row[index].strip() if index < len(row) else ""

    for row in reader:
        if not any(str(value).strip() for value in row):
            continue
        line = reader.line_num
        try:
            code, name, ects = validate_course(
                cell(row, "code"), cell(row, "name"), cell(row, "ects")
            )
        except CatalogValidationError as exc:
            raise CatalogValidationError(f"Row {line}: {exc}") from None
        if code in courses:
            raise CatalogValidationError(
                f"Row {line}: duplicate course code {code} "
                f"(first seen on row {seen_lines[code]})."
            )
        courses[code] = (name, ects)
        seen_lines[code] = line
    if not courses:
        raise CatalogValidationError("CSV file has no course rows.")
    return courses


def load_seed_catalog(path: str) -> dict[str, tuple[str, float]]:
    """Read ``code,name,ects`` rows from a CSV seed file (bad rows skipped)."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise CatalogValidationError(
            f"Could not read the seed catalog {path}: {exc}"
        ) from None
    courses: dict[str, tuple[str, float]] = {}
    for row in rows:
        try:
            code, name, ects = validate_course(
                row.get("code"), row.get("name"), row.get("ects")
            )
        except CatalogValidationError:
            continue
        courses.setdefault(code, (name, ects))
    return courses


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


# -- storage ------------------------------------------------------------------


class CatalogStore:
    """SQLite-backed course store shared by the HTTP handlers."""

    def __init__(
        self, db_path: str, seed_path: str | None = None, reseed: bool = False
    ) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with self._lock, closing(self._connect()) as conn:
            conn.executescript(SCHEMA)
            conn.execute("PRAGMA journal_mode=WAL")
            if reseed:
                if not seed_path:
                    raise CatalogValidationError("A seed CSV is required to reseed.")
                seed = load_seed_catalog(seed_path)
                with conn:
                    conn.execute("DELETE FROM courses")
                    conn.executemany(
                        "INSERT INTO courses (code, name, ects) VALUES (?, ?, ?)",
                        [(code, name, ects) for code, (name, ects) in sorted(seed.items())],
                    )
                    self._set_meta(conn, "seeded", "1")
                    self._bump(conn)
                return
            if self._meta(conn, "seeded") is None:
                seed = {}
                if seed_path:
                    try:
                        seed = load_seed_catalog(seed_path)
                    except CatalogValidationError as exc:
                        print(f"Warning: {exc}", file=sys.stderr)
                with conn:
                    conn.executemany(
                        "INSERT INTO courses (code, name, ects) VALUES (?, ?, ?)",
                        [(code, name, ects) for code, (name, ects) in sorted(seed.items())],
                    )
                    self._set_meta(conn, "seeded", "1")
                    self._set_meta(conn, "revision", "1")
                    self._set_meta(conn, "updated_at", utc_now())

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    @staticmethod
    def _meta(conn: sqlite3.Connection, key: str) -> str | None:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    @staticmethod
    def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def _bump(self, conn: sqlite3.Connection) -> tuple[int, str]:
        revision = int(self._meta(conn, "revision") or 0) + 1
        updated_at = utc_now()
        self._set_meta(conn, "revision", str(revision))
        self._set_meta(conn, "updated_at", updated_at)
        return revision, updated_at

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "code": str(row["code"]),
            "name": str(row["name"]),
            "ects": float(row["ects"]),
        }

    def get_catalog(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT code, name, ects FROM courses ORDER BY code"
            ).fetchall()
            revision = int(self._meta(conn, "revision") or 0)
            updated_at = self._meta(conn, "updated_at") or ""
        courses = [self._row_to_dict(row) for row in rows]
        return {
            "version": API_VERSION,
            "revision": revision,
            "updated_at": updated_at,
            "count": len(courses),
            "courses": courses,
        }

    def health(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            count = int(conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0])
            revision = int(self._meta(conn, "revision") or 0)
            updated_at = self._meta(conn, "updated_at") or ""
        return {
            "status": "ok",
            "version": API_VERSION,
            "courses": count,
            "revision": revision,
            "updated_at": updated_at,
        }

    def upsert_course(
        self, code: Any, name: Any, ects: Any
    ) -> tuple[dict[str, Any], bool, int]:
        clean_code, clean_name, clean_ects = validate_course(code, name, ects)
        with self._lock, closing(self._connect()) as conn:
            exists = (
                conn.execute(
                    "SELECT 1 FROM courses WHERE code = ?", (clean_code,)
                ).fetchone()
                is not None
            )
            with conn:
                conn.execute(
                    "INSERT INTO courses (code, name, ects) VALUES (?, ?, ?) "
                    "ON CONFLICT(code) DO UPDATE SET "
                    "name = excluded.name, ects = excluded.ects",
                    (clean_code, clean_name, clean_ects),
                )
                revision, _updated_at = self._bump(conn)
        return (
            {"code": clean_code, "name": clean_name, "ects": clean_ects},
            not exists,
            revision,
        )

    def delete_course(self, code: Any) -> tuple[str, bool, int]:
        clean_code = normalise_code(code)
        with self._lock, closing(self._connect()) as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM courses WHERE code = ?", (clean_code,)
                )
                if cursor.rowcount == 0:
                    revision = int(self._meta(conn, "revision") or 0)
                    return clean_code, False, revision
                revision, _updated_at = self._bump(conn)
        return clean_code, True, revision

    def import_courses(
        self,
        courses: dict[str, tuple[str, float]],
        replace: bool = False,
    ) -> dict[str, Any]:
        """Atomically merge or replace the catalog from validated CSV rows."""
        if not courses:
            raise CatalogValidationError("CSV file has no course rows.")
        with self._lock, closing(self._connect()) as conn:
            existing = {
                str(row["code"]): (str(row["name"]), float(row["ects"]))
                for row in conn.execute("SELECT code, name, ects FROM courses")
            }
            created = updated = unchanged = 0
            upserts: list[tuple[str, str, float]] = []
            for code, (name, ects) in sorted(courses.items()):
                previous = existing.get(code)
                if previous is None:
                    created += 1
                    upserts.append((code, name, ects))
                elif previous != (name, ects):
                    updated += 1
                    upserts.append((code, name, ects))
                else:
                    unchanged += 1
            removed = sorted(set(existing) - set(courses)) if replace else []
            changed = bool(upserts or removed)
            with conn:
                if upserts:
                    conn.executemany(
                        "INSERT INTO courses (code, name, ects) VALUES (?, ?, ?) "
                        "ON CONFLICT(code) DO UPDATE SET "
                        "name = excluded.name, ects = excluded.ects",
                        upserts,
                    )
                if removed:
                    conn.executemany(
                        "DELETE FROM courses WHERE code = ?",
                        [(code,) for code in removed],
                    )
                if changed:
                    revision, updated_at = self._bump(conn)
                else:
                    revision = int(self._meta(conn, "revision") or 0)
                    updated_at = self._meta(conn, "updated_at") or ""
            total = int(conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0])
        return {
            "mode": "replace" if replace else "merge",
            "created": created,
            "updated": updated,
            "unchanged": unchanged,
            "removed": len(removed),
            "total": total,
            "revision": revision,
            "updated_at": updated_at,
            "changed": changed,
        }


# -- HTTP server --------------------------------------------------------------


class CatalogHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        store: CatalogStore,
        admin_key: str,
        quiet: bool = False,
    ) -> None:
        self.store = store
        self.admin_key = admin_key
        self.quiet = quiet
        super().__init__(address, CatalogRequestHandler)


class CatalogRequestHandler(BaseHTTPRequestHandler):
    server: CatalogHTTPServer
    server_version = "GpaCatalog/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if not self.server.quiet:
            sys.stderr.write(
                "%s - %s\n" % (self.address_string(), format % args)
            )

    # -- response helpers ---------------------------------------------------

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        headers: dict[str, str] | None = None,
        head_only: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if not head_only and body:
            self.wfile.write(body)

    def _send_json(
        self,
        status: int,
        payload: Any,
        headers: dict[str, str] | None = None,
        head_only: bool = False,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(
            status,
            body,
            "application/json; charset=utf-8",
            {"Cache-Control": "no-store", **(headers or {})},
            head_only=head_only,
        )

    def _send_not_modified(self, etag: str) -> None:
        self.send_response(304)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _read_json(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ApiError(411, "Content-Length header is required.")
        try:
            length = int(raw_length)
        except ValueError:
            raise ApiError(400, "Invalid Content-Length header.") from None
        if length < 0:
            raise ApiError(400, "Invalid Content-Length header.")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise ApiError(413, "Request body is too large.")
        body = self.rfile.read(length)
        if not body:
            raise ApiError(400, "Request body must be a JSON object.")
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Request body must be valid JSON.") from None
        if not isinstance(data, dict):
            raise ApiError(400, "Request body must be a JSON object.")
        return data

    def _read_csv_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ApiError(411, "Content-Length header is required.")
        try:
            length = int(raw_length)
        except ValueError:
            raise ApiError(400, "Invalid Content-Length header.") from None
        if length < 0:
            raise ApiError(400, "Invalid Content-Length header.")
        if length > MAX_IMPORT_BYTES:
            self.close_connection = True
            raise ApiError(
                413,
                f"CSV file is too large (maximum {MAX_IMPORT_BYTES // 1024} KB).",
            )
        if length == 0:
            raise ApiError(400, "CSV file is empty.")
        body = self.rfile.read(length)
        if not body:
            raise ApiError(400, "CSV file is empty.")
        return body

    def _require_admin(self) -> None:
        supplied = self.headers.get("X-Admin-Key")
        if not supplied:
            raise ApiError(401, "Admin key required (X-Admin-Key header).")
        if not hmac.compare_digest(supplied.strip(), self.server.admin_key):
            raise ApiError(403, "Invalid admin key.")

    # -- request methods ----------------------------------------------------

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("GET", head_only=True)

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def _dispatch(self, method: str, head_only: bool = False) -> None:
        try:
            path = urlsplit(self.path).path.rstrip("/") or "/"
            if method == "GET":
                self._handle_get(path, head_only)
            elif method == "PUT":
                self._handle_put(path)
            elif method == "POST":
                self._handle_post(path)
            elif method == "DELETE":
                self._handle_delete(path)
            else:
                raise ApiError(
                    405,
                    "Method not allowed.",
                    {"Allow": "GET, HEAD, PUT, POST, DELETE"},
                )
        except ApiError as exc:
            # An error raised before the request body was read leaves those
            # bytes on the socket; close the connection so the next request
            # on it cannot be parsed from the leftover body.
            self.close_connection = True
            self._send_json(
                exc.status,
                {"error": exc.message},
                headers=exc.headers,
                head_only=head_only,
            )
        except CatalogValidationError as exc:
            self.close_connection = True
            self._send_json(400, {"error": str(exc)}, head_only=head_only)
        except Exception:  # pragma: no cover - defensive last resort
            traceback.print_exc()
            self.close_connection = True
            self._send_json(500, {"error": "Server error."}, head_only=head_only)

    def _handle_get(self, path: str, head_only: bool) -> None:
        if path == "/":
            self._send_json(
                200,
                {
                    "name": "GPA Calculator course catalog",
                    "api_version": API_VERSION,
                    "courses": "/api/courses",
                    "import": "/api/courses/import",
                    "health": "/api/health",
                    "admin": "/admin",
                },
                head_only=head_only,
            )
            return
        if path == "/api/health":
            self._send_json(200, self.server.store.health(), head_only=head_only)
            return
        if path == "/api/courses":
            payload = self.server.store.get_catalog()
            etag = f'"catalog-{payload["revision"]}"'
            if self._etag_matches(etag):
                self._send_not_modified(etag)
                return
            self._send_json(
                200,
                payload,
                headers={"ETag": etag, "Cache-Control": "no-cache"},
                head_only=head_only,
            )
            return
        if path in ("/admin", "/admin/"):
            self._send(
                200,
                ADMIN_HTML.encode("utf-8"),
                "text/html; charset=utf-8",
                {"Cache-Control": "no-store"},
                head_only=head_only,
            )
            return
        raise ApiError(404, "Not found.")

    def _etag_matches(self, etag: str) -> bool:
        header = self.headers.get("If-None-Match")
        if not header:
            return False
        for candidate in header.split(","):
            value = candidate.strip()
            if value == "*" or value == etag or value == f"W/{etag}":
                return True
        return False

    def _course_code_from_path(self, path: str) -> str:
        prefix = "/api/courses/"
        if not path.startswith(prefix):
            raise ApiError(404, "Not found.")
        raw = unquote(path[len(prefix):])
        if not raw or "/" in raw:
            raise ApiError(404, "Not found.")
        return raw

    def _handle_put(self, path: str) -> None:
        raw_code = self._course_code_from_path(path)
        self._require_admin()
        body = self._read_json()
        if "name" not in body or "ects" not in body:
            raise ApiError(400, "Both 'name' and 'ects' are required.")
        if "code" in body:
            if normalise_code(body["code"]) != normalise_code(raw_code):
                raise ApiError(400, "The code in the path and body do not match.")
        course, created, revision = self.server.store.upsert_course(
            raw_code, body.get("name"), body.get("ects")
        )
        self._send_json(
            201 if created else 200,
            {"course": course, "created": created, "revision": revision},
        )

    def _handle_delete(self, path: str) -> None:
        raw_code = self._course_code_from_path(path)
        self._require_admin()
        code, deleted, revision = self.server.store.delete_course(raw_code)
        if not deleted:
            raise ApiError(404, f"Course {code} was not found.")
        self._send_json(200, {"deleted": code, "revision": revision})

    def _handle_post(self, path: str) -> None:
        if path != "/api/courses/import":
            raise ApiError(
                405,
                "Method not allowed.",
                {"Allow": "GET, HEAD, PUT, DELETE"},
            )
        self._require_admin()
        query = parse_qs(urlsplit(self.path).query)
        mode = (query.get("mode") or ["merge"])[0].strip().lower()
        if mode not in IMPORT_MODES:
            raise ApiError(400, "mode must be 'merge' or 'replace'.")
        courses = parse_catalog_csv(self._read_csv_body())
        result = self.server.store.import_courses(
            courses, replace=(mode == "replace")
        )
        self._send_json(200, result)


# -- browser admin panel ------------------------------------------------------

ADMIN_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GPA Calculator - Course catalog admin</title>
<style>
:root { --burgundy:#8E1B3A; --bg:#F7F3F4; --card:#fff; --line:#E7DCE0; --text:#2B1B21; --muted:#6E5A62; }
* { box-sizing: border-box; }
body { margin:0; font-family: "Segoe UI", system-ui, sans-serif; background:var(--bg); color:var(--text); }
header { background:var(--burgundy); color:#fff; padding:18px 24px; }
header h1 { margin:0; font-size:20px; }
header p { margin:4px 0 0; opacity:.85; font-size:13px; }
main { max-width: 980px; margin: 22px auto 60px; padding: 0 18px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; margin-bottom:16px; }
.row { display:flex; gap:10px; flex-wrap:wrap; align-items:end; }
label { display:flex; flex-direction:column; gap:4px; font-size:12px; color:var(--muted); font-weight:600; }
input, select { font:inherit; padding:8px 10px; border:1px solid #CDB9C0; border-radius:6px; color:var(--text); background:#fff; }
input[type="file"] { padding:6px; }
input:focus, select:focus { outline:2px solid rgba(142,27,58,.25); border-color:var(--burgundy); }
button { font:inherit; cursor:pointer; border:0; border-radius:6px; padding:8px 14px; background:var(--burgundy); color:#fff; font-weight:600; }
button.secondary { background:#fff; color:var(--burgundy); border:1px solid #CDB9C0; }
button.danger { background:#fff; color:#A3202C; border:1px solid #E3B5B9; }
button:disabled { opacity:.5; cursor:not-allowed; }
#status { margin-top:10px; font-size:13px; min-height:18px; }
#status.ok { color:#1B6B3A; }
#status.err { color:#A3202C; }
.grid-head { display:grid; grid-template-columns: 110px 1fr 86px 150px; gap:8px; padding:0 6px 6px; font-size:11px; font-weight:700; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
#list { display:flex; flex-direction:column; gap:6px; max-height:62vh; overflow:auto; padding-right:4px; }
.item { display:grid; grid-template-columns: 110px 1fr 86px 150px; gap:8px; align-items:center; padding:6px; border:1px solid var(--line); border-radius:8px; background:#fff; }
.item .code { font-weight:700; font-size:13px; word-break:break-all; }
.item input { width:100%; padding:6px 8px; }
.item .actions { display:flex; gap:6px; }
.item .actions button { padding:6px 10px; font-size:13px; }
.muted { color:var(--muted); font-size:13px; }
#count { font-weight:400; color:var(--muted); font-size:13px; }
@media (max-width: 720px) {
  .grid-head { display:none; }
  .item { grid-template-columns: 1fr 1fr; }
  .item .code, .item .actions { grid-column: 1 / -1; }
}
</style>
</head>
<body>
<header>
  <h1>GPA Calculator - Course catalog admin</h1>
  <p>Edit course names and ECTS values, or upload a CSV course list. Apps pick up changes on their next launch.</p>
</header>
<main>
  <section class="card">
    <div class="row">
      <label>Admin key
        <input id="key" type="password" autocomplete="off" placeholder="Enter admin key" style="min-width:260px">
      </label>
      <button id="keyBtn" type="button">Use key</button>
      <button id="forgetBtn" type="button" class="secondary">Forget key</button>
    </div>
    <div id="status" role="status"></div>
  </section>
  <section class="card">
    <strong>Upload course list (CSV)</strong>
    <p class="muted" style="margin:6px 0 10px">Columns: <code>code,name,ects</code>. Every row is validated before the catalog changes; one bad row rejects the whole file.</p>
    <div class="row">
      <label>CSV file
        <input id="csvFile" type="file" accept=".csv,text/csv">
      </label>
      <label>Mode
        <select id="importMode">
          <option value="merge">Update / merge courses</option>
          <option value="replace">Replace whole catalog</option>
        </select>
      </label>
      <button id="uploadBtn" type="button">Upload CSV</button>
    </div>
  </section>
  <section class="card">
    <div class="row" style="justify-content:space-between; align-items:center; margin-bottom:10px">
      <strong>Courses <span id="count"></span></strong>
      <input id="search" type="search" placeholder="Search code or name" style="min-width:220px">
    </div>
    <div class="grid-head"><div>Code</div><div>Name</div><div>ECTS</div><div></div></div>
    <div id="list"><div class="muted">Loading...</div></div>
  </section>
  <section class="card">
    <strong>Add a course</strong>
    <div class="row" style="margin-top:10px">
      <label>Code <input id="newCode" placeholder="e.g. ECC301" maxlength="24" style="width:130px"></label>
      <label style="flex:1; min-width:220px">Name <input id="newName" placeholder="Course name" maxlength="80"></label>
      <label>ECTS <input id="newEcts" type="text" inputmode="decimal" placeholder="e.g. 5" style="width:90px"></label>
      <button id="addBtn" type="button">Add course</button>
    </div>
  </section>
</main>
<script>
(function () {
  "use strict";
  var KEY_STORAGE = "gpa_catalog_admin_key";
  var courses = [];
  var keyInput = document.getElementById("key");
  var statusEl = document.getElementById("status");
  var listEl = document.getElementById("list");
  var countEl = document.getElementById("count");
  var searchEl = document.getElementById("search");
  var fileInput = document.getElementById("csvFile");
  var importMode = document.getElementById("importMode");

  function setStatus(text, kind) {
    statusEl.textContent = text || "";
    statusEl.className = kind || "";
  }
  function adminKey() {
    return (sessionStorage.getItem(KEY_STORAGE) || "").trim();
  }
  function saveKey(value) {
    sessionStorage.setItem(KEY_STORAGE, value.trim());
    keyInput.value = value.trim();
  }
  function request(method, url, body) {
    var opts = { method: method, headers: { "Accept": "application/json" } };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    if (method !== "GET") {
      opts.headers["X-Admin-Key"] = adminKey();
    }
    return fetch(url, opts).then(function (resp) {
      return resp.text().then(function (text) {
        var data = {};
        try { data = text ? JSON.parse(text) : {}; } catch (err) { data = {}; }
        if (!resp.ok) {
          throw new Error(data.error || ("Request failed (" + resp.status + ")"));
        }
        return data;
      });
    });
  }
  function loadCourses(showMessage) {
    return request("GET", "/api/courses").then(function (data) {
      courses = data.courses || [];
      render();
      if (showMessage) {
        setStatus("Loaded " + courses.length + " courses (revision " + data.revision + ").", "ok");
      }
    }).catch(function (err) {
      setStatus("Could not load courses: " + err.message, "err");
    });
  }
  function render() {
    var query = searchEl.value.trim().toLowerCase();
    var shown = courses.filter(function (c) {
      return !query || (c.code + " " + c.name).toLowerCase().indexOf(query) !== -1;
    });
    countEl.textContent = "(" + shown.length + (shown.length !== courses.length ? " of " + courses.length : "") + ")";
    listEl.textContent = "";
    if (!shown.length) {
      var empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = "No courses match.";
      listEl.appendChild(empty);
      return;
    }
    shown.forEach(function (course) {
      var row = document.createElement("div");
      row.className = "item";
      var code = document.createElement("div");
      code.className = "code";
      code.textContent = course.code;
      var nameInput = document.createElement("input");
      nameInput.value = course.name;
      nameInput.maxLength = 80;
      nameInput.setAttribute("aria-label", "Name for " + course.code);
      var ectsInput = document.createElement("input");
      ectsInput.value = String(course.ects);
      ectsInput.inputMode = "decimal";
      ectsInput.setAttribute("aria-label", "ECTS for " + course.code);
      var actions = document.createElement("div");
      actions.className = "actions";
      var save = document.createElement("button");
      save.type = "button";
      save.textContent = "Save";
      save.title = "Save changes to " + course.code;
      var del = document.createElement("button");
      del.type = "button";
      del.textContent = "Delete";
      del.className = "danger";
      del.title = "Delete " + course.code;
      save.addEventListener("click", function () {
        if (!adminKey()) {
          setStatus("Enter the admin key first.", "err");
          keyInput.focus();
          return;
        }
        save.disabled = true;
        request("PUT", "/api/courses/" + encodeURIComponent(course.code), {
          name: nameInput.value,
          ects: ectsInput.value
        }).then(function (data) {
          course.name = data.course.name;
          course.ects = data.course.ects;
          nameInput.value = course.name;
          ectsInput.value = String(course.ects);
          setStatus("Saved " + course.code + " (" + course.ects + " ECTS).", "ok");
        }).catch(function (err) {
          setStatus("Could not save " + course.code + ": " + err.message, "err");
        }).then(function () {
          save.disabled = false;
        });
      });
      del.addEventListener("click", function () {
        if (!adminKey()) {
          setStatus("Enter the admin key first.", "err");
          keyInput.focus();
          return;
        }
        if (!window.confirm("Delete " + course.code + " - " + course.name + "?")) {
          return;
        }
        del.disabled = true;
        request("DELETE", "/api/courses/" + encodeURIComponent(course.code))
          .then(function () { return loadCourses(false); })
          .then(function () { setStatus("Deleted " + course.code + ".", "ok"); })
          .catch(function (err) {
            setStatus("Could not delete " + course.code + ": " + err.message, "err");
            del.disabled = false;
          });
      });
      actions.appendChild(save);
      actions.appendChild(del);
      row.appendChild(code);
      row.appendChild(nameInput);
      row.appendChild(ectsInput);
      row.appendChild(actions);
      listEl.appendChild(row);
    });
  }

  document.getElementById("keyBtn").addEventListener("click", function () {
    var value = keyInput.value.trim();
    if (!value) {
      setStatus("Enter the admin key first.", "err");
      return;
    }
    saveKey(value);
    setStatus("Admin key saved for this browser tab.", "ok");
  });
  document.getElementById("forgetBtn").addEventListener("click", function () {
    sessionStorage.removeItem(KEY_STORAGE);
    keyInput.value = "";
    setStatus("Admin key forgotten for this tab.", "ok");
  });
  document.getElementById("addBtn").addEventListener("click", function () {
    if (!adminKey()) {
      setStatus("Enter the admin key first.", "err");
      keyInput.focus();
      return;
    }
    var code = document.getElementById("newCode").value.trim();
    var name = document.getElementById("newName").value.trim();
    var ects = document.getElementById("newEcts").value.trim();
    if (!code || !name || !ects) {
      setStatus("Code, name and ECTS are all required.", "err");
      return;
    }
    var btn = document.getElementById("addBtn");
    btn.disabled = true;
    request("PUT", "/api/courses/" + encodeURIComponent(code), {
      name: name,
      ects: ects
    }).then(function (data) {
      setStatus((data.created ? "Added " : "Updated ") + data.course.code + " (" + data.course.ects + " ECTS).", "ok");
      document.getElementById("newCode").value = "";
      document.getElementById("newName").value = "";
      document.getElementById("newEcts").value = "";
      return loadCourses(false);
    }).catch(function (err) {
      setStatus("Could not add course: " + err.message, "err");
    }).then(function () {
      btn.disabled = false;
    });
  });
  document.getElementById("uploadBtn").addEventListener("click", function () {
    if (!adminKey()) {
      setStatus("Enter the admin key first.", "err");
      keyInput.focus();
      return;
    }
    var file = fileInput.files && fileInput.files[0];
    if (!file) {
      setStatus("Choose a CSV file first.", "err");
      return;
    }
    var mode = importMode.value;
    if (mode === "replace" && !window.confirm(
      "Replace the entire catalog with this CSV? Courses not in the file will be deleted."
    )) {
      return;
    }
    var btn = this;
    btn.disabled = true;
    setStatus("Uploading " + file.name + "...", "");
    file.arrayBuffer().then(function (buffer) {
      return fetch("/api/courses/import?mode=" + encodeURIComponent(mode), {
        method: "POST",
        headers: {
          "Accept": "application/json",
          "Content-Type": "text/csv",
          "X-Admin-Key": adminKey()
        },
        body: buffer
      }).then(function (resp) {
        return resp.text().then(function (text) {
          var data = {};
          try { data = text ? JSON.parse(text) : {}; } catch (err) { data = {}; }
          if (!resp.ok) {
            throw new Error(data.error || ("Upload failed (" + resp.status + ")"));
          }
          return data;
        });
      });
    }).then(function (data) {
      setStatus(
        "Imported " + file.name + ": " + data.created + " added, " +
        data.updated + " updated, " + data.unchanged + " unchanged" +
        (data.removed ? ", " + data.removed + " removed" : "") +
        ". Catalog now has " + data.total + " courses (revision " + data.revision + ").",
        "ok"
      );
      fileInput.value = "";
      return loadCourses(false);
    }).catch(function (err) {
      setStatus("Could not import CSV: " + err.message, "err");
    }).then(function () {
      btn.disabled = false;
    });
  });
  searchEl.addEventListener("input", render);

  var savedKey = adminKey();
  if (savedKey) {
    keyInput.value = savedKey;
  }
  loadCourses(false);
})();
</script>
</body>
</html>
"""


# -- command line -------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Course catalog server for GPA Calculator."
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("GPA_CATALOG_HOST", DEFAULT_HOST),
        help=f"address to bind (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(
            os.environ.get("PORT")
            or os.environ.get("GPA_CATALOG_PORT")
            or DEFAULT_PORT
        ),
        help=f"port to listen on (default: {DEFAULT_PORT}, or $PORT)",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("GPA_CATALOG_DB") or DEFAULT_DB,
        help=f"SQLite database file (default: {DEFAULT_DB})",
    )
    default_seed = os.environ.get("GPA_CATALOG_SEED") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), DEFAULT_SEED
    )
    parser.add_argument(
        "--seed",
        default=default_seed,
        help="CSV file used to seed a new database (columns: code,name,ects)",
    )
    parser.add_argument(
        "--admin-key",
        default=None,
        help=f"admin key for edits (or set {ADMIN_KEY_ENV})",
    )
    parser.add_argument(
        "--reseed",
        action="store_true",
        help="replace every stored course with the seed CSV on startup",
    )
    parser.add_argument(
        "--quiet", action="store_true", help="do not log every HTTP request"
    )
    args = parser.parse_args(argv)

    admin_key = (
        args.admin_key
        if args.admin_key is not None
        else os.environ.get(ADMIN_KEY_ENV, "")
    ).strip()
    generated_key = False
    if not admin_key:
        admin_key = secrets.token_urlsafe(24)
        generated_key = True

    try:
        store = CatalogStore(args.db, args.seed, reseed=args.reseed)
    except CatalogValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    try:
        server = CatalogHTTPServer(
            (args.host, args.port), store, admin_key, quiet=args.quiet
        )
    except OSError as exc:
        print(
            f"Error: could not listen on {args.host}:{args.port}: {exc}",
            file=sys.stderr,
        )
        return 2
    host, port = server.server_address[:2]
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    health = store.health()
    print(f"Catalog server: http://{shown_host}:{port}", flush=True)
    print(f"  API:   http://{shown_host}:{port}/api/courses", flush=True)
    print(f"  Admin: http://{shown_host}:{port}/admin", flush=True)
    print(
        f"  DB:    {os.path.abspath(args.db)} "
        f"({health['courses']} courses, revision {health['revision']})",
        flush=True,
    )
    if generated_key:
        print(
            "  Admin key (generated for this run; set GPA_ADMIN_KEY to keep "
            f"one): {admin_key}",
            flush=True,
        )
    else:
        print("  Admin key: configured", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
