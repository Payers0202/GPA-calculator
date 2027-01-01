"""Tests for the course catalog server and the app's catalog sync."""

from __future__ import annotations

import http.client
import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch
import urllib.error
import urllib.request

from catalog_server import (
    API_VERSION,
    CatalogHTTPServer,
    CatalogStore,
    CatalogValidationError,
    MAX_BODY_BYTES,
    MAX_IMPORT_BYTES,
    validate_course,
)
from gpa_calculator import (
    APP_NAME,
    APP_VERSION,
    CATALOG_URL_FILENAME,
    DEFAULT_CATALOG_URL,
    CatalogCourse,
    CatalogError,
    CatalogSnapshot,
    GpaCalculatorApp,
    catalog_cache_path,
    catalog_snapshot_from_payload,
    fetch_catalog_from_server,
    load_catalog_cache,
    parse_catalog_records,
    resolve_catalog_url,
    save_catalog_cache,
)

SEED_ROWS = (
    ("MTH101", "Calculus", 6),
    ("ECC206", "Statics", 7),
    ("PHY101", "Physics", 5),
)
ADMIN_KEY = "test-admin-key"
AUTH = {"X-Admin-Key": ADMIN_KEY}


def write_seed(path: str, rows=SEED_ROWS) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("code,name,ects\n")
        for code, name, ects in rows:
            handle.write(f"{code},{name},{ects}\n")


def request(
    base: str,
    method: str,
    path: str,
    payload: object | None = None,
    headers: dict[str, str] | None = None,
    raw_body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    data = raw_body
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base + path, data=data, method=method, headers=dict(headers or {})
    )
    if data is not None and not any(
        name.casefold() == "content-type" for name in (headers or {})
    ):
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
        headers = dict(exc.headers)
        exc.close()
        return status, headers, body


class LiveServer:
    """A real catalog server bound to an ephemeral localhost port."""

    def __init__(
        self,
        folder: str,
        rows=SEED_ROWS,
        admin_key: str = ADMIN_KEY,
        db_name: str = "catalog.sqlite3",
    ) -> None:
        self.folder = folder
        self.seed_path = os.path.join(folder, "seed.csv")
        write_seed(self.seed_path, rows)
        self.db_path = os.path.join(folder, db_name)
        self.store = CatalogStore(self.db_path, self.seed_path)
        self.admin_key = admin_key
        self.server = CatalogHTTPServer(
            ("127.0.0.1", 0), self.store, admin_key, quiet=True
        )
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class CatalogServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = LiveServer(self.temp.name)
        self.addCleanup(self.server.close)

    def get_catalog(self) -> dict:
        status, _headers, body = request(self.server.base, "GET", "/api/courses")
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_seeded_catalog_json_etag_health_and_pages(self) -> None:
        status, headers, body = request(
            self.server.base, "GET", "/api/courses"
        )
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        self.assertEqual(headers["ETag"], '"catalog-1"')
        self.assertNotIn(ADMIN_KEY, body.decode("utf-8"))

        data = json.loads(body)
        self.assertEqual(data["version"], API_VERSION)
        self.assertEqual(data["revision"], 1)
        self.assertEqual(data["count"], 3)
        self.assertEqual(
            [c["code"] for c in data["courses"]], ["ECC206", "MTH101", "PHY101"]
        )
        self.assertEqual(
            data["courses"][0], {"code": "ECC206", "name": "Statics", "ects": 7.0}
        )
        self.assertTrue(data["updated_at"].endswith("Z"))

        # A matching ETag saves bandwidth; a stale one returns the list again.
        status, headers, body = request(
            self.server.base,
            "GET",
            "/api/courses",
            headers={"If-None-Match": '"catalog-1"'},
        )
        self.assertEqual(status, 304)
        self.assertEqual(body, b"")
        self.assertEqual(headers["ETag"], '"catalog-1"')
        status, _headers, body = request(
            self.server.base,
            "GET",
            "/api/courses",
            headers={"If-None-Match": '"catalog-0"'},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["courses"]), 3)

        status, _headers, body = request(
            self.server.base, "GET", "/api/health"
        )
        self.assertEqual(status, 200)
        health = json.loads(body)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["courses"], 3)
        self.assertEqual(health["revision"], 1)

        status, headers, body = request(self.server.base, "GET", "/")
        self.assertEqual(status, 200)
        info = json.loads(body)
        self.assertEqual(info["courses"], "/api/courses")
        self.assertEqual(info["admin"], "/admin")

        status, headers, body = request(self.server.base, "GET", "/admin")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        html = body.decode("utf-8")
        self.assertIn("Course catalog admin", html)
        self.assertIn("X-Admin-Key", html)
        self.assertEqual(request(self.server.base, "GET", "/admin")[0], 200)

        status, _headers, body = request(self.server.base, "GET", "/missing")
        self.assertEqual(status, 404)
        self.assertIn("error", json.loads(body))

        status, headers, body = request(
            self.server.base, "POST", "/api/courses", {"code": "X"}
        )
        self.assertEqual(status, 405)
        self.assertIn("GET", headers["Allow"])
        self.assertIn("error", json.loads(body))

        status, headers, body = request(self.server.base, "HEAD", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)

    def test_admin_key_is_required_for_changes(self) -> None:
        payload = {"name": "Statics", "ects": 8}
        self.assertEqual(
            request(
                self.server.base, "PUT", "/api/courses/ECC206", payload
            )[0],
            401,
        )
        self.assertEqual(
            request(
                self.server.base,
                "PUT",
                "/api/courses/ECC206",
                payload,
                headers={"X-Admin-Key": "wrong"},
            )[0],
            403,
        )
        self.assertEqual(
            request(self.server.base, "DELETE", "/api/courses/ECC206")[0], 401
        )
        self.assertEqual(
            request(
                self.server.base,
                "DELETE",
                "/api/courses/ECC206",
                headers={"X-Admin-Key": "wrong"},
            )[0],
            403,
        )
        data = self.get_catalog()
        self.assertEqual(data["revision"], 1)
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["courses"][0]["ects"], 7.0)

    def test_rejected_request_closes_connection_before_leftover_body(self) -> None:
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.server.port, timeout=5
        )
        try:
            conn.request(
                "PUT",
                "/api/courses/ECC206",
                body=json.dumps({"name": "Statics", "ects": 8}),
                headers={
                    "X-Admin-Key": "wrong",
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, 403)
            self.assertEqual(response.getheader("Connection"), "close")
            self.assertIn("Invalid admin key", body.decode("utf-8"))
        finally:
            conn.close()
        # A fresh connection still works right after the rejected write.
        status, _headers, _body = request(
            self.server.base,
            "PUT",
            "/api/courses/ECC206",
            {"name": "Statics", "ects": 8},
            headers=AUTH,
        )
        self.assertEqual(status, 200)

    def test_put_adds_updates_and_delete_removes_with_revisions(self) -> None:
        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/ecc211",
            {"name": "  Engineering   Materials ", "ects": "7"},
            headers=AUTH,
        )
        self.assertEqual(status, 201)
        data = json.loads(body)
        self.assertTrue(data["created"])
        self.assertEqual(data["revision"], 2)
        self.assertEqual(
            data["course"],
            {"code": "ECC211", "name": "Engineering Materials", "ects": 7.0},
        )

        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/ECC211",
            {"name": "Engineering Materials", "ects": "7,5"},
            headers=AUTH,
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data["created"])
        self.assertEqual(data["revision"], 3)
        self.assertEqual(data["course"]["ects"], 7.5)

        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/MTH101",
            {"name": "Calculus I", "ects": 8},
            headers=AUTH,
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["revision"], 4)

        catalog = self.get_catalog()
        self.assertEqual(catalog["revision"], 4)
        self.assertEqual(catalog["count"], 4)
        by_code = {c["code"]: c for c in catalog["courses"]}
        self.assertEqual(by_code["ECC211"]["ects"], 7.5)
        self.assertEqual(by_code["MTH101"]["name"], "Calculus I")
        self.assertEqual(by_code["MTH101"]["ects"], 8.0)

        status, _headers, body = request(
            self.server.base,
            "DELETE",
            "/api/courses/ECC211",
            headers=AUTH,
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"deleted": "ECC211", "revision": 5})
        status, _headers, body = request(
            self.server.base,
            "DELETE",
            "/api/courses/ECC211",
            headers=AUTH,
        )
        self.assertEqual(status, 404)
        self.assertIn("ECC211", json.loads(body)["error"])
        catalog = self.get_catalog()
        self.assertEqual(catalog["revision"], 5)
        self.assertEqual(catalog["count"], 3)
        self.assertEqual(
            [c["code"] for c in catalog["courses"]],
            ["ECC206", "MTH101", "PHY101"],
        )

    def test_csv_import_merges_updates_and_reports_counts(self) -> None:
        csv_bytes = (
            b"code,name,ects\r\n"
            b"MTH101,Calculus I,8\r\n"
            b"PHY101,Physics,5\r\n"
            b"NEW101,New Course,4\r\n"
        )
        upload_headers = {**AUTH, "Content-Type": "text/csv"}
        status, _headers, body = request(
            self.server.base,
            "POST",
            "/api/courses/import",
            raw_body=csv_bytes,
            headers=upload_headers,
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["mode"], "merge")
        self.assertEqual(
            {key: data[key] for key in (
                "created", "updated", "unchanged", "removed", "total", "revision"
            )},
            {
                "created": 1,
                "updated": 1,
                "unchanged": 1,
                "removed": 0,
                "total": 4,
                "revision": 2,
            },
        )
        self.assertTrue(data["changed"])
        catalog = self.get_catalog()
        self.assertEqual(catalog["revision"], 2)
        by_code = {c["code"]: c for c in catalog["courses"]}
        self.assertEqual(by_code["MTH101"], {"code": "MTH101", "name": "Calculus I", "ects": 8.0})
        self.assertEqual(by_code["PHY101"]["name"], "Physics")
        self.assertEqual(by_code["NEW101"]["ects"], 4.0)
        self.assertEqual(by_code["ECC206"]["name"], "Statics")  # untouched in merge mode
        status, headers, _body = request(
            self.server.base,
            "GET",
            "/api/courses",
            headers={"If-None-Match": '"catalog-1"'},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["ETag"], '"catalog-2"')

        # Uploading the same data again is a no-op and does not bump revision.
        status, _headers, body = request(
            self.server.base,
            "POST",
            "/api/courses/import",
            raw_body=csv_bytes,
            headers=upload_headers,
        )
        self.assertEqual(status, 200)
        again = json.loads(body)
        self.assertEqual(again["created"], 0)
        self.assertEqual(again["updated"], 0)
        self.assertEqual(again["unchanged"], 3)
        self.assertFalse(again["changed"])
        self.assertEqual(again["revision"], 2)

    def test_csv_import_replace_removes_missing_courses(self) -> None:
        csv_text = (
            "\ufeffCourse Code;Course Name;ECTS Value\r\n"
            "mth101;Calculus II;6,5\r\n"
            "PHY101;Physics;5\r\n"
        )
        status, _headers, body = request(
            self.server.base,
            "POST",
            "/api/courses/import?mode=replace",
            raw_body=csv_text.encode("utf-8"),
            headers={**AUTH, "Content-Type": "text/csv; charset=utf-8"},
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["mode"], "replace")
        self.assertEqual(
            {key: data[key] for key in (
                "created", "updated", "unchanged", "removed", "total", "revision"
            )},
            {
                "created": 0,
                "updated": 1,
                "unchanged": 1,
                "removed": 1,
                "total": 2,
                "revision": 2,
            },
        )
        catalog = self.get_catalog()
        self.assertEqual(
            [(c["code"], c["name"], c["ects"]) for c in catalog["courses"]],
            [("MTH101", "Calculus II", 6.5), ("PHY101", "Physics", 5.0)],
        )
        # Same replace again: only unchanged rows, revision stays put.
        status, _headers, body = request(
            self.server.base,
            "POST",
            "/api/courses/import?mode=replace",
            raw_body=csv_text.encode("utf-8"),
            headers={**AUTH, "Content-Type": "text/csv"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["revision"], 2)
        self.assertEqual(json.loads(body)["removed"], 0)

    def test_csv_import_requires_admin_and_rejects_bad_files_atomically(
        self,
    ) -> None:
        csv_ok = b"code,name,ects\nNEW101,New Course,4\n"
        status, _headers, body = request(
            self.server.base, "POST", "/api/courses/import", raw_body=csv_ok
        )
        self.assertEqual(status, 401)
        status, _headers, _body = request(
            self.server.base,
            "POST",
            "/api/courses/import",
            raw_body=csv_ok,
            headers={"X-Admin-Key": "wrong"},
        )
        self.assertEqual(status, 403)
        status, _headers, body = request(
            self.server.base,
            "POST",
            "/api/courses/import?mode=destroy",
            raw_body=csv_ok,
            headers=AUTH,
        )
        self.assertEqual(status, 400)
        self.assertIn("merge", json.loads(body)["error"])

        bad_files = (
            (b"", "empty"),
            (b"code,name\nNEW101,New Course\n", "must include code, name and ects"),
            (b"code,name,ects\nNEW101,New Course,4\nBAD,,5\n", "Row 3"),
            (
                b"code,name,ects\nNEW101,New Course,4\nNEW101,Again,5\n",
                "duplicate course code",
            ),
            (b"code,name,ects\nNEW101,New Course,nope\n", "Row 2"),
        )
        for raw, expected in bad_files:
            with self.subTest(raw=raw):
                status, _headers, body = request(
                    self.server.base,
                    "POST",
                    "/api/courses/import",
                    raw_body=raw,
                    headers={**AUTH, "Content-Type": "text/csv"},
                )
                self.assertEqual(status, 400)
                self.assertIn(expected, json.loads(body)["error"])
        self.assertEqual(self.get_catalog()["revision"], 1)
        self.assertEqual(self.get_catalog()["count"], 3)

        conn = http.client.HTTPConnection(
            "127.0.0.1", self.server.port, timeout=5
        )
        try:
            conn.putrequest("POST", "/api/courses/import")
            conn.putheader("X-Admin-Key", ADMIN_KEY)
            conn.putheader("Content-Type", "text/csv")
            conn.putheader("Content-Length", str(MAX_IMPORT_BYTES + 1))
            conn.endheaders()
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, 413)
        finally:
            conn.close()
        self.assertIn("too large", json.loads(body)["error"])
        self.assertEqual(self.get_catalog()["revision"], 1)

    def test_admin_page_includes_csv_upload_controls(self) -> None:
        status, _headers, body = request(self.server.base, "GET", "/admin")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('id="csvFile"', html)
        self.assertIn('id="importMode"', html)
        self.assertIn('id="uploadBtn"', html)
        self.assertIn("/api/courses/import", html)
        self.assertIn("Replace whole catalog", html)

    def test_changes_survive_restart_and_deleting_all_stays_deleted(self) -> None:
        status, _headers, _body = request(
            self.server.base,
            "PUT",
            "/api/courses/ECC206",
            {"name": "Statics", "ects": 8},
            headers=AUTH,
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            request(
                self.server.base, "DELETE", "/api/courses/PHY101", headers=AUTH
            )[0],
            200,
        )
        self.assertEqual(
            request(
                self.server.base,
                "PUT",
                "/api/courses/NEW101",
                {"name": "New Course", "ects": 4},
                headers=AUTH,
            )[0],
            201,
        )
        reopened = CatalogStore(self.server.db_path, self.server.seed_path)
        catalog = reopened.get_catalog()
        self.assertEqual(catalog["revision"], 4)
        self.assertEqual(
            [c["code"] for c in catalog["courses"]], ["ECC206", "MTH101", "NEW101"]
        )
        self.assertEqual(catalog["courses"][0]["ects"], 8.0)

        # Deleting every course must not trigger a reseed on the next launch.
        for code in ("ECC206", "MTH101", "NEW101"):
            self.assertEqual(
                request(
                    self.server.base,
                    "DELETE",
                    f"/api/courses/{code}",
                    headers=AUTH,
                )[0],
                200,
            )
        self.assertEqual(self.get_catalog()["count"], 0)
        again = CatalogStore(self.server.db_path, self.server.seed_path)
        self.assertEqual(again.health()["courses"], 0)
        self.assertEqual(again.get_catalog()["revision"], 7)

    def test_reseed_restores_seed_values(self) -> None:
        self.assertEqual(
            request(
                self.server.base,
                "PUT",
                "/api/courses/ECC206",
                {"name": "Statics", "ects": 8},
                headers=AUTH,
            )[0],
            200,
        )
        self.assertEqual(
            request(
                self.server.base,
                "PUT",
                "/api/courses/NEW101",
                {"name": "New Course", "ects": 4},
                headers=AUTH,
            )[0],
            201,
        )
        reseeded = CatalogStore(
            self.server.db_path, self.server.seed_path, reseed=True
        )
        catalog = reseeded.get_catalog()
        self.assertEqual(catalog["revision"], 4)
        self.assertEqual(
            [c["code"] for c in catalog["courses"]], ["ECC206", "MTH101", "PHY101"]
        )
        by_code = {c["code"]: c for c in catalog["courses"]}
        self.assertEqual(by_code["ECC206"]["ects"], 7.0)
        with self.assertRaises(CatalogValidationError):
            CatalogStore(os.path.join(self.temp.name, "x.db"), None, reseed=True)
        with self.assertRaises(CatalogValidationError):
            CatalogStore(
                os.path.join(self.temp.name, "y.db"),
                os.path.join(self.temp.name, "missing.csv"),
                reseed=True,
            )

    def test_invalid_requests_return_json_errors(self) -> None:
        before = self.get_catalog()
        bad_bodies = (
            ({"ects": 7}, "Both 'name' and 'ects'"),
            ({"name": "Statics"}, "Both 'name' and 'ects'"),
            ({"name": "Statics", "ects": -1}, "between 0 and 30"),
            ({"name": "Statics", "ects": 31}, "between 0 and 30"),
            ({"name": "Statics", "ects": "abc"}, "between 0 and 30"),
            ({"name": "Statics", "ects": "7.125"}, "2 decimal places"),
            ({"name": "Statics", "ects": True}, "between 0 and 30"),
            ({"name": "Statics", "ects": None}, "between 0 and 30"),
            ({"name": "   ", "ects": 7}, "name is required"),
            ({"name": "x" * 81, "ects": 7}, "80 characters"),
            ({"code": "OTHER", "name": "Statics", "ects": 7}, "do not match"),
        )
        for payload, expected in bad_bodies:
            with self.subTest(payload=payload):
                status, _headers, body = request(
                    self.server.base,
                    "PUT",
                    "/api/courses/ECC206",
                    payload,
                    headers=AUTH,
                )
                self.assertEqual(status, 400)
                self.assertIn(expected, json.loads(body)["error"])
        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/" + "A" * 25,
            {"name": "Long Code", "ects": 5},
            headers=AUTH,
        )
        self.assertEqual(status, 400)
        self.assertIn("24 characters", json.loads(body)["error"])
        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/ABCDEFGHIJKLMNOPQRST",
            {"name": "N" * 68, "ects": 5},
            headers=AUTH,
        )
        self.assertEqual(status, 400)
        self.assertIn("90 characters", json.loads(body)["error"])
        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/%20%20",
            {"name": "Blank Code", "ects": 5},
            headers=AUTH,
        )
        self.assertEqual(status, 400)
        self.assertIn("code is required", json.loads(body)["error"].casefold())
        for raw in (b"{bad", b"[1, 2]"):
            status, _headers, body = request(
                self.server.base,
                "PUT",
                "/api/courses/ECC206",
                raw_body=raw,
                headers=AUTH,
            )
            self.assertEqual(status, 400)
            self.assertIn("error", json.loads(body))
        status, _headers, body = request(
            self.server.base,
            "PUT",
            "/api/courses/ECC206",
            raw_body=b"",
            headers=AUTH,
        )
        self.assertEqual(status, 400)
        # A body that announces more than the limit is refused before reading.
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.server.port, timeout=5
        )
        try:
            conn.putrequest("PUT", "/api/courses/ECC206")
            conn.putheader("X-Admin-Key", ADMIN_KEY)
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(MAX_BODY_BYTES + 1))
            conn.endheaders()
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, 413)
        finally:
            conn.close()
        self.assertIn("too large", json.loads(body)["error"])
        self.assertEqual(request(self.server.base, "GET", "/api/courses/X")[0], 404)
        after = self.get_catalog()
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["courses"], before["courses"])

    def test_missing_seed_starts_empty_with_warning(self) -> None:
        db_path = os.path.join(self.temp.name, "empty.sqlite3")
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            store = CatalogStore(db_path, os.path.join(self.temp.name, "nope.csv"))
        self.assertIn("Warning", stderr.getvalue())
        self.assertEqual(store.health()["courses"], 0)
        self.assertEqual(store.get_catalog()["courses"], [])
        self.assertEqual(store.get_catalog()["revision"], 1)

    def test_validate_course_normalises_values(self) -> None:
        self.assertEqual(
            validate_course(" ecc206 ", "  Statics  ", " 7,50 "),
            ("ECC206", "Statics", 7.5),
        )
        self.assertEqual(validate_course("X", "Zero", "-0")[2], 0.0)
        for code, name, ects in (
            ("", "Name", 5),
            ("C" * 25, "Name", 5),
            ("X", "", 5),
            ("X", "N" * 81, 5),
            ("X", "Name", -0.5),
            ("X", "Name", 30.01),
            ("X", "Name", float("nan")),
            ("X", "Name", float("inf")),
        ):
            with self.subTest(code=code[:5], ects=ects):
                with self.assertRaises(CatalogValidationError):
                    validate_course(code, name, ects)


class CatalogClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def make_server(self) -> LiveServer:
        server = LiveServer(self.temp.name)
        self.addCleanup(server.close)
        return server

    def test_fetch_downloads_validated_catalog_and_reflects_updates(self) -> None:
        server = self.make_server()
        snapshot = fetch_catalog_from_server(server.base + "/")
        self.assertEqual(snapshot.revision, 1)
        self.assertTrue(snapshot.updated_at.endswith("Z"))
        self.assertEqual(
            [c.code for c in snapshot.courses], ["ECC206", "MTH101", "PHY101"]
        )
        self.assertEqual(snapshot.courses[0].ects, 7.0)
        self.assertEqual(
            snapshot.courses[1].choice, "MTH101 - Calculus (6 ECTS)"
        )

        status, _headers, _body = request(
            server.base,
            "PUT",
            "/api/courses/ECC206",
            {"name": "Statics", "ects": 8},
            headers=AUTH,
        )
        self.assertEqual(status, 200)
        updated = fetch_catalog_from_server(server.base, timeout=2)
        self.assertEqual(updated.revision, 2)
        self.assertEqual(updated.courses[0].ects, 8.0)

    def test_fetch_errors_become_catalog_error(self) -> None:
        server = self.make_server()
        with self.assertRaises(CatalogError) as caught:
            fetch_catalog_from_server(server.base + "/missing", timeout=2)
        self.assertIn("HTTP 404", str(caught.exception))

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            closed_port = sock.getsockname()[1]
        with self.assertRaises(CatalogError) as caught:
            fetch_catalog_from_server(
                f"http://127.0.0.1:{closed_port}", timeout=1
            )
        self.assertIn("Could not reach", str(caught.exception))

    def test_snapshot_payload_validation_skips_bad_rows(self) -> None:
        payload = {
            "revision": 5,
            "updated_at": "2026-12-30T10:00:00Z",
            "courses": [
                {"code": "mth101", "name": "  Calculus   I ", "ects": "7"},
                {"code": "MTH101", "name": "Duplicate", "ects": 5},
                {"code": "B102", "name": "Zero ECTS", "ects": 0},
                {"code": "BAD1", "name": "Negative", "ects": -1},
                {"code": "BAD2", "name": "Too high", "ects": 31},
                {"code": "BAD3", "name": "Bool", "ects": True},
                {"code": "BAD4", "name": "No ECTS"},
                {"code": 5, "name": "Bad code", "ects": 5},
                {"code": "BAD5", "name": "", "ects": 5},
                {"code": "BAD6", "name": "x" * 90, "ects": 5},
                "not a dict",
            ],
        }
        snapshot = catalog_snapshot_from_payload(payload)
        self.assertEqual(snapshot.revision, 5)
        self.assertEqual(snapshot.updated_at, "2026-12-30T10:00:00Z")
        self.assertEqual(
            snapshot.courses,
            (
                CatalogCourse("B102", "Zero ECTS", 0.0),
                CatalogCourse("MTH101", "Calculus I", 7.0),
            ),
        )
        for bad in (
            None,
            [],
            {},
            {"courses": []},
            {"courses": "nope"},
            {"courses": [{"code": "", "name": "x", "ects": 1}]},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(CatalogError):
                    catalog_snapshot_from_payload(bad)
        odd_meta = catalog_snapshot_from_payload(
            {
                "revision": "not a number",
                "updated_at": 123,
                "courses": [{"code": "X1", "name": "Test", "ects": 4}],
            }
        )
        self.assertEqual(odd_meta.revision, 0)
        self.assertEqual(odd_meta.updated_at, "")
        with self.assertRaises(CatalogError):
            parse_catalog_records("not a list")

    def test_resolve_catalog_url_precedence_and_disable(self) -> None:
        session = os.path.join(self.temp.name, "session.json")
        config = os.path.join(self.temp.name, CATALOG_URL_FILENAME)
        with patch.dict(os.environ, {"GPA_CATALOG_URL": ""}):
            self.assertEqual(
                resolve_catalog_url("https://example.com/", session),
                "https://example.com",
            )
            for disabled in ("off", "OFF", "none", "disabled", "0", "", "  "):
                self.assertIsNone(resolve_catalog_url(disabled, session))
            for invalid in ("ftp://example.com", "example.com", "http://"):
                self.assertIsNone(resolve_catalog_url(invalid, session))
            self.assertEqual(
                resolve_catalog_url(None, session), DEFAULT_CATALOG_URL
            )
            self.assertEqual(
                resolve_catalog_url(None, None), DEFAULT_CATALOG_URL
            )
            with open(config, "w", encoding="utf-8") as handle:
                handle.write(" https://file.example/api/ \n")
            self.assertEqual(
                resolve_catalog_url(None, session),
                "https://file.example/api",
            )
            with open(config, "w", encoding="utf-8") as handle:
                handle.write("off")
            self.assertIsNone(resolve_catalog_url(None, session))
            with open(config, "w", encoding="utf-8") as handle:
                handle.write("not a url")
            self.assertIsNone(resolve_catalog_url(None, session))
        with patch.dict(os.environ, {"GPA_CATALOG_URL": "https://env.example/"}):
            self.assertEqual(
                resolve_catalog_url(None, session), "https://env.example"
            )
            self.assertEqual(
                resolve_catalog_url("http://arg.example", session),
                "http://arg.example",
            )
            self.assertIsNone(resolve_catalog_url("off", session))

    def test_cache_round_trip_and_corruption(self) -> None:
        folder = os.path.join(self.temp.name, "cache")
        session = os.path.join(folder, "session.json")
        path = catalog_cache_path(session)
        self.assertEqual(path, os.path.join(folder, "courses_cache.json"))
        snapshot = CatalogSnapshot(
            (
                CatalogCourse("A101", "Alpha", 3.0),
                CatalogCourse("B102", "Beta", 0.0),
            ),
            4,
            "2026-12-30T10:00:00Z",
        )
        self.assertTrue(save_catalog_cache(path, snapshot))
        self.assertEqual(load_catalog_cache(path), snapshot)
        self.assertIsNone(load_catalog_cache(os.path.join(folder, "missing.json")))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("not json")
        self.assertIsNone(load_catalog_cache(path))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"courses": []}, handle)
        self.assertIsNone(load_catalog_cache(path))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"courses": [{"code": "X", "name": "Bad", "ects": -1}]}, handle)
        self.assertIsNone(load_catalog_cache(path))


class CatalogAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.session_path = os.path.join(self.temp.name, "session.json")

    def make_app(self, **kwargs) -> GpaCalculatorApp:
        try:
            app = GpaCalculatorApp(session_path=self.session_path, **kwargs)
        except Exception as exc:  # pragma: no cover - display-less systems
            import tkinter as tk

            if isinstance(exc, tk.TclError):
                self.skipTest(f"Tkinter display is unavailable: {exc}")
            raise
        app.withdraw()
        self.addCleanup(self.destroy_app, app)
        return app

    @staticmethod
    def destroy_app(app: GpaCalculatorApp) -> None:
        try:
            app.destroy()
        except Exception:
            pass

    def test_app_prefers_cache_and_falls_back_to_bundled(self) -> None:
        snapshot = CatalogSnapshot(
            (
                CatalogCourse("ECC206", "Statics", 8.0),
                CatalogCourse("TST101", "Test Course", 9.0),
            ),
            4,
            "2026-12-30T10:00:00Z",
        )
        cache_path = catalog_cache_path(self.session_path)
        self.assertTrue(save_catalog_cache(cache_path, snapshot))
        app = self.make_app(catalog_url="off")
        self.assertEqual(app._catalog_source, "cache")
        self.assertEqual(app._catalog_revision, 4)
        self.assertEqual(app.course_catalog, snapshot.courses)
        self.assertEqual(
            tuple(app.course_combo.cget("values")),
            ("ECC206 - Statics (8 ECTS)", "TST101 - Test Course (9 ECTS)"),
        )
        app.name_var.set("TST101")
        app._on_course_chosen()
        self.assertEqual(app.name_var.get(), "TST101 - Test Course")
        self.assertEqual(app.credits_var.get(), "9")

        with open(cache_path, "w", encoding="utf-8") as handle:
            handle.write("broken cache")
        second = self.make_app(catalog_url="off")
        self.assertEqual(second._catalog_source, "bundled")
        self.assertEqual(len(second.course_catalog), 624)
        ecc206 = next(c for c in second.course_catalog if c.code == "ECC206")
        self.assertEqual(ecc206.ects, 7.0)
        self.assertEqual(
            second._catalog_url, None
        )

    def test_sync_refreshes_dropdown_cache_and_keeps_data_on_failure(self) -> None:
        app = self.make_app(catalog_url="http://127.0.0.1:9")
        self.assertEqual(app._catalog_source, "bundled")
        self.assertEqual(len(app.course_catalog), 624)
        self.assertEqual(app._catalog_url, "http://127.0.0.1:9")
        snapshot = CatalogSnapshot(
            (
                CatalogCourse("ECC206", "Statics", 8.0),
                CatalogCourse("NEW101", "New Course", 4.0),
            ),
            7,
            "2026-12-30T10:00:00Z",
        )
        cache_path = catalog_cache_path(self.session_path)
        with patch(
            "gpa_calculator.fetch_catalog_from_server", return_value=snapshot
        ) as fetch:
            self.assertTrue(app.refresh_course_catalog())
        fetch.assert_called_once_with("http://127.0.0.1:9")
        self.assertEqual(app._catalog_source, "server")
        self.assertEqual(app._catalog_revision, 7)
        self.assertEqual(app.course_catalog, snapshot.courses)
        self.assertEqual(
            tuple(app.course_combo.cget("values")),
            ("ECC206 - Statics (8 ECTS)", "NEW101 - New Course (4 ECTS)"),
        )
        self.assertEqual(load_catalog_cache(cache_path), snapshot)

        app.name_var.set("ECC206")
        app._on_course_chosen()
        self.assertEqual(app.name_var.get(), "ECC206 - Statics")
        self.assertEqual(app.credits_var.get(), "8")

        # A failed refresh leaves the downloaded list and cache untouched.
        with patch(
            "gpa_calculator.fetch_catalog_from_server",
            side_effect=CatalogError("offline"),
        ):
            self.assertFalse(app.refresh_course_catalog())
        self.assertEqual(app._catalog_source, "server")
        self.assertEqual(app.course_catalog, snapshot.courses)
        self.assertEqual(load_catalog_cache(cache_path), snapshot)

        # Disabled URL never touches the network.
        app._catalog_url = None
        with patch("gpa_calculator.fetch_catalog_from_server") as fetch:
            self.assertFalse(app.refresh_course_catalog())
        fetch.assert_not_called()

    def test_async_refresh_updates_in_background_and_survives_errors(self) -> None:
        app = self.make_app(catalog_url="http://catalog.test:8765")
        snapshot = CatalogSnapshot(
            (
                CatalogCourse("ECC206", "Statics", 8.0),
                CatalogCourse("NEW101", "New Course", 4.0),
            ),
            7,
            "2026-12-30T10:00:00Z",
        )
        cache_path = catalog_cache_path(self.session_path)
        with patch(
            "gpa_calculator.fetch_catalog_from_server", return_value=snapshot
        ) as fetch:
            app.refresh_course_catalog_async()
            self.assertTrue(app._catalog_syncing)
            # A second call while one is in flight is ignored.
            app.refresh_course_catalog_async()
            deadline = time.time() + 4
            while app._catalog_syncing and time.time() < deadline:
                app.update()
                time.sleep(0.02)
        self.assertFalse(app._catalog_syncing)
        self.assertEqual(fetch.call_count, 1)
        fetch.assert_called_once_with("http://catalog.test:8765")
        self.assertEqual(app._catalog_source, "server")
        self.assertEqual(app.course_catalog, snapshot.courses)
        self.assertEqual(load_catalog_cache(cache_path), snapshot)
        self.assertIsNone(app._catalog_poll_job)

        # A network failure keeps the last good list and cache.
        with patch(
            "gpa_calculator.fetch_catalog_from_server",
            side_effect=CatalogError("server down"),
        ):
            app.refresh_course_catalog_async()
            deadline = time.time() + 4
            while app._catalog_syncing and time.time() < deadline:
                app.update()
                time.sleep(0.02)
        self.assertFalse(app._catalog_syncing)
        self.assertEqual(app._catalog_source, "server")
        self.assertEqual(app.course_catalog, snapshot.courses)
        self.assertEqual(load_catalog_cache(cache_path), snapshot)
        self.assertIsNone(app._catalog_poll_job)

    def test_closing_cancels_pending_catalog_poll(self) -> None:
        app = self.make_app(catalog_url="http://catalog.test:8765")
        release = threading.Event()

        def slow_fetch(url, timeout=0):
            release.wait(timeout=0.5)
            return CatalogSnapshot((CatalogCourse("X1", "Test", 4.0),), 1, "")

        with patch(
            "gpa_calculator.fetch_catalog_from_server", side_effect=slow_fetch
        ):
            app.refresh_course_catalog_async()
            self.assertIsNotNone(app._catalog_poll_job)
            app._on_close()
            self.assertTrue(app._closing)
            self.assertIsNone(app._catalog_poll_job)
        release.set()


if __name__ == "__main__":
    unittest.main()
