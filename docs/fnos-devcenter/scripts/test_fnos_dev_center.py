#!/usr/bin/env python3
"""Tests for fnos_dev_center.py using a local fake console API."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest import mock


SCRIPT_DIR = Path(__file__).resolve().parent
CLI_PATH = SCRIPT_DIR / "fnos_dev_center.py"
SPEC = importlib.util.spec_from_file_location("fnos_dev_center", CLI_PATH)
assert SPEC and SPEC.loader
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


def chain_fingerprint(data: bytes) -> str:
    state = bytes(32)
    for offset in range(0, len(data), 512 * 1024):
        block_hash = hashlib.sha256(data[offset : offset + 512 * 1024]).digest()
        state = hashlib.sha256(state + block_hash).digest()
    return state.hex()


class FakeState:
    def __init__(self) -> None:
        self.requests: List[str] = []
        self.raw_bodies: Dict[str, bytes] = {}
        self.upload_payload: Optional[Dict[str, Any]] = None
        self.chunk_indexes: List[int] = []
        self.chunk_hashes: Dict[int, str] = {}
        self.completed = False
        self.version_status = "draft"
        self.submit_payload: Optional[Dict[str, Any]] = None
        self.published = False
        self.created_payload: Optional[Dict[str, Any]] = None
        self.whoami_unauthorized = False
        self.download_count = 0
        self.lock = threading.Lock()


class FakeHandler(BaseHTTPRequestHandler):
    state: FakeState

    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def _body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length)

    def _json(self, data: Any, *, status: int = 200, code: int = 0) -> None:
        payload = json.dumps({"code": code, "message": "ok" if code == 0 else "error", "data": data})
        body = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self) -> None:
        with self.state.lock:
            self.state.requests.append("{} {}".format(self.command, self.path))

    def _save_body(self, path: str, body: bytes) -> None:
        with self.state.lock:
            self.state.raw_bodies[path] = body

    def do_GET(self) -> None:
        self._record()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == "/console/api/v1/me":
            if self.state.whoami_unauthorized:
                self._json(None, status=401, code=10002)
            else:
                self._json({"id": "dev_test", "name": "Test Developer"})
            return
        if path == "/console/api/v1/applications/creation-check":
            self._json({"allowed": True})
            return
        if path == "/console/api/v1/applications/uploads":
            self._json([{"upload_id": "upload_123", "state": "running"}])
            return
        if path == "/console/api/v1/applications/app_123":
            self._json(
                {
                    "id": "app_123",
                    "name": "Example App",
                    "package_name": "com.example.app",
                    "versions": [],
                }
            )
            return
        if path == "/console/api/v1/applications/uploads/upload_123":
            if self.state.completed:
                self._json(
                    {
                        "upload_id": "upload_123",
                        "application_id": "app_123",
                        "batch_id": "batch_test",
                        "state": "succeeded",
                        "stage": "done",
                        "version_uid": "version_123",
                        "error_code": 0,
                        "error_reason": "",
                    }
                )
            else:
                self._json(
                    {
                        "upload_id": "upload_123",
                        "chunk_size": 512 * 1024,
                        "total_chunks": 3,
                        "uploaded": [0],
                        "state": "running",
                        "stage": "chunk_receive",
                        "developer_chunk_concurrency": 2,
                        "application_id": "app_123",
                        "batch_id": "batch_test",
                        "version_uid": None,
                    }
                )
            return
        if path == "/console/api/v1/applications/app_123/versions/version_123":
            self._json(
                {
                    "id": "version_123",
                    "application_id": "app_123",
                    "version": "1.0.0",
                    "platform": "all",
                    "status": self.state.version_status,
                    "package_file": "example.fpk",
                }
            )
            return
        if path in (
            "/console/api/v1/applications/app_123/versions/v1",
            "/console/api/v1/applications/app_123/versions/v2",
        ):
            version_id = path.rsplit("/", 1)[-1]
            self._json(
                {
                    "id": version_id,
                    "application_id": "app_123",
                    "status": "draft",
                }
            )
            return
        if path == "/console/api/v1/reviews/list":
            query = urllib.parse.parse_qs(parsed.query)
            self._json(
                {
                    "list": [
                        {
                            "review_id": "review_1",
                            "nickname": "User",
                            "rating": 5,
                            "content": "Works",
                            "reply_filter": query.get("reply_filter"),
                        }
                    ],
                    "total": 1,
                }
            )
            return
        if path == "/console/api/v1/apps/review-queue":
            self._json({"list": [{"version_id": "v1", "app_id": "app_123"}]})
            return
        if path == "/console/api/v1/me/beta-group":
            self._json({"devices": [], "apps": []})
            return
        if path == "/console/api/v1/me/certificate":
            self._json({"status": "active", "can_issue": True, "certificate": None})
            return
        if path == "/console/api/v1/me/certificate/events":
            self._json({"list": [{"type": "created", "display_id": "cert_1"}]})
            return
        if path == "/console/api/v1/me/certificate/download":
            with self.state.lock:
                self.state.download_count += 1
            body = b"-----BEGIN CERTIFICATE-----\ntest\n-----END CERTIFICATE-----\n"
            self.send_response(200)
            self.send_header("Content-Type", "application/x-x509-ca-cert")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self._json(None, status=404, code=13004)

    def do_POST(self) -> None:
        self._record()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._body()
        self._save_body(path, body)
        if path == "/console/api/v1/applications":
            self.state.created_payload = json.loads(body.decode("utf-8"))
            self._json(
                {
                    "id": "app_new",
                    "name": self.state.created_payload["name"],
                    "package_name": self.state.created_payload["appName"],
                }
            )
            return
        if path == "/console/api/v1/applications/uploads":
            self.state.upload_payload = json.loads(body.decode("utf-8"))
            self._json(
                {
                    "upload_id": "upload_123",
                    "chunk_size": 512 * 1024,
                    "total_chunks": 3,
                    "uploaded": [0],
                    "state": "running",
                    "stage": "chunk_receive",
                    "developer_chunk_concurrency": 2,
                    "application_id": "app_123",
                    "batch_id": "batch_test",
                    "version_uid": None,
                }
            )
            return
        if path == "/console/api/v1/applications/uploads/upload_123/complete":
            self.state.completed = True
            self._json({})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/submit":
            self.state.submit_payload = json.loads(body.decode("utf-8"))
            self._json({"id": "v1", "status": "submitted"})
            return
        if path == "/console/api/v1/applications/app_123/versions/version_123/publish":
            if self.state.version_status != "approved":
                self._json(None, status=409, code=13005)
                return
            self.state.published = True
            self._json({"id": "version_123", "status": "online"})
            return
        if path == "/console/api/v1/reviews/reply":
            self._json({})
            return
        if path == "/console/api/v1/reviews/feedback":
            self._json({})
            return
        if path == "/console/api/v1/me/beta-group/devices":
            self._json({"id": "device_1"})
            return
        if path == "/console/api/v1/me/beta-group/apps":
            self._json({})
            return
        if path == "/console/api/v1/me/phone/verification-codes":
            self._json({})
            return
        if path == "/console/api/v1/me/phone":
            self._json({})
            return
        if path == "/console/api/v1/me/email/verification-codes":
            self._json({})
            return
        if path == "/console/api/v1/me/email":
            self._json({})
            return
        if path == "/console/api/v1/me/password/verification-codes":
            self._json({})
            return
        if path == "/console/api/v1/me/password":
            self._json({})
            return
        if path == "/console/api/v1/me/certificate":
            if b'name="csr"' not in body:
                self._json(None, status=400, code=10001)
            else:
                self._json({"display_id": "cert_1"})
            return
        if path == "/console/api/v1/me/certificate/revoke":
            self._json({})
            return
        if path == "/console/api/v1/auth/email/login":
            payload = json.dumps(
                {"code": 0, "message": "ok", "data": {"verification_required": False}}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "token=abc123; Path=/; HttpOnly")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/withdraw":
            self._json({"id": "v1", "status": "draft"})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/unpublish":
            self._json({"id": "v1", "status": "offline"})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/posters/revert":
            self._json({"id": "v1"})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/posters/upload":
            if b'name="poster"' not in body:
                self._json(None, status=400, code=10001)
            else:
                self._json({"url": "/api/v1/posters/test.png"})
            return
        if path == "/console/api/v1/applications/app_123/history/verification-codes":
            self._json({})
            return
        if path == "/console/api/v1/applications/app_123/history/offline":
            self._json({})
            return
        if path == "/console/api/v1/apps/app_123/versions/v1/review":
            self._json({"id": "v1", "status": "approved"})
            return
        if path == "/console/api/v1/applications/versions/upload":
            if b'name="package"' not in body:
                self._json(None, status=400, code=10001)
            else:
                self._json({"id": "legacy_v1", "status": "draft"})
            return
        self._json(None, status=404, code=13004)

    def do_PUT(self) -> None:
        self._record()
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._body()
        self._save_body(path, body)
        parts = path.strip("/").split("/")
        if (
            len(parts) == 8
            and parts[:4] == ["console", "api", "v1", "applications"]
            and parts[-2] == "chunks"
        ):
            index = int(parts[-1])
            digest = hashlib.sha256(body).hexdigest()
            if self.headers.get("X-Chunk-SHA256") != digest:
                self._json(None, status=400, code=10001)
                return
            with self.state.lock:
                self.state.chunk_indexes.append(index)
                self.state.chunk_hashes[index] = digest
            self._json({})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/settings":
            self._json({"id": "v1", "poster_changes": True})
            return
        if path == "/console/api/v1/applications/app_123/versions/v1/posters":
            self._json({"id": "v1"})
            return
        if path == "/console/api/v1/me/beta-group/devices/device_1":
            self._json({})
            return
        self._json(None, status=404, code=13004)

    def do_DELETE(self) -> None:
        self._record()
        path = urllib.parse.urlsplit(self.path).path
        if path in (
            "/console/api/v1/applications/app_123",
            "/console/api/v1/applications/app_123/versions/v1",
            "/console/api/v1/applications/uploads/upload_123",
            "/console/api/v1/me/beta-group/devices/device_1",
        ):
            self._json({})
            return
        if path == "/console/api/v1/me/beta-group/apps/com.example.app":
            self._json({})
            return
        self._json(None, status=404, code=13004)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = FakeState()
        handler = type("BoundFakeHandler", (FakeHandler,), {"state": self.state})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = "http://127.0.0.1:{}/console/api/v1".format(
            self.server.server_address[1]
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def run_cli(self, *args: str, cookie: str = "session=test") -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env.pop("FNOS_DEV_COOKIE_FILE", None)
        env["FNOS_DEV_COOKIE"] = cookie
        return subprocess.run(
            [
                sys.executable,
                str(CLI_PATH),
                "--base-url",
                self.base_url,
                "--timeout",
                "5",
                *args,
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
            check=False,
        )

    def test_cookie_parser_supports_netscape_and_raw(self) -> None:
        jar = (
            "# Netscape HTTP Cookie File\n"
            "#HttpOnly_.fnnas.com\tTRUE\t/\tTRUE\t0\tsession\tabc\n"
            ".example.com\tTRUE\t/\tTRUE\t0\tother\tignored\n"
        )
        self.assertEqual(CLI._parse_cookie_text(jar, "developer.fnnas.com"), "session=abc")
        self.assertEqual(
            CLI._parse_cookie_text("Cookie: a=1; b=2\n", "developer.fnnas.com"),
            "a=1; b=2",
        )

    def test_fingerprint_uses_chained_512k_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.fpk"
            data = bytes(range(251)) * 5000
            path.write_bytes(data)
            fingerprint, size = CLI.calculate_fingerprint(path)
        self.assertEqual(size, len(data))
        self.assertEqual(fingerprint, chain_fingerprint(data))

    def test_whoami(self) -> None:
        result = self.run_cli("whoami")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["id"], "dev_test")

    def test_whoami_reports_expired_session(self) -> None:
        self.state.whoami_unauthorized = True
        result = self.run_cli("whoami")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], 10002)

    def test_create_app_requires_yes(self) -> None:
        result = self.run_cli(
            "create-app",
            "--name",
            "Example App",
            "--app-name",
            "com.example.app",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state.requests, [])

    def test_create_app(self) -> None:
        result = self.run_cli(
            "create-app",
            "--name",
            "Example App",
            "--app-name",
            "com.example.app",
            "--yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(
            self.state.created_payload,
            {"name": "Example App", "appName": "com.example.app"},
        )
        self.assertEqual(json.loads(result.stdout)["data"]["application_id"], "app_new")

    def test_chunked_upload_resumes_existing_chunks(self) -> None:
        data = bytes(range(251)) * 5000
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.fpk"
            path.write_bytes(data)
            result = self.run_cli(
                "upload",
                "--app-id",
                "app_123",
                "--fpk",
                str(path),
                "--concurrency",
                "2",
                "--poll-interval",
                "0.01",
                "--wait-timeout",
                "5",
                "--yes",
            )

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIsNotNone(self.state.upload_payload)
        self.assertEqual(self.state.upload_payload["fingerprint"], chain_fingerprint(data))
        self.assertEqual(self.state.upload_payload["size"], len(data))
        self.assertEqual(sorted(self.state.chunk_indexes), [1, 2])
        self.assertEqual(self.state.chunk_hashes[1], hashlib.sha256(data[524288:1048576]).hexdigest())
        self.assertEqual(self.state.chunk_hashes[2], hashlib.sha256(data[1048576:]).hexdigest())
        payload = json.loads(result.stdout)
        self.assertEqual(payload["data"]["version_id"], "version_123")

    def test_chunk_retry_handles_15004_and_5xx(self) -> None:
        class FlakyClient:
            def __init__(self) -> None:
                self.calls = 0

            def put_chunk(self, *_args: Any, **_kwargs: Any) -> Dict[str, Any]:
                self.calls += 1
                if self.calls == 1:
                    raise CLI.ApiError("busy", code=15004, http_status=200)
                if self.calls == 2:
                    raise CLI.ApiError("unavailable", http_status=503)
                return {}

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "small.fpk"
            path.write_bytes(b"x" * 1024)
            client = FlakyClient()
            with mock.patch.object(CLI.time, "sleep") as sleep:
                index = CLI._upload_one_chunk(
                    client,
                    "upload_123",
                    path,
                    0,
                    512 * 1024,
                    path.stat().st_size,
                    max_retries=8,
                )
        self.assertEqual(index, 0)
        self.assertEqual(client.calls, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_submit_multiple_versions(self) -> None:
        result = self.run_cli(
            "submit",
            "--app-id",
            "app_123",
            "--version-id",
            "v1",
            "--version-id",
            "v2",
            "--review-note",
            "Release 1.0",
            "--yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(
            self.state.submit_payload,
            {"review_note": "Release 1.0", "version_ids": ["v1", "v2"]},
        )

    def test_publish_requires_approved_status(self) -> None:
        blocked = self.run_cli(
            "publish",
            "--app-id",
            "app_123",
            "--version-id",
            "version_123",
            "--yes",
        )
        self.assertEqual(blocked.returncode, 1)
        self.assertFalse(self.state.published)

        self.state.version_status = "approved"
        result = self.run_cli(
            "publish",
            "--app-id",
            "app_123",
            "--version-id",
            "version_123",
            "--yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertTrue(self.state.published)

    def test_api_passthrough_get_and_write_guard(self) -> None:
        read_result = self.run_cli("api", "--method", "GET", "--path", "/me")
        self.assertEqual(read_result.returncode, 0, read_result.stderr + read_result.stdout)
        read_payload = json.loads(read_result.stdout)
        self.assertEqual(read_payload["data"]["data"]["id"], "dev_test")

        blocked = self.run_cli(
            "api",
            "--method",
            "POST",
            "--path",
            "/applications/app_123/versions/v1/submit",
            "--json",
            "{}",
        )
        self.assertEqual(blocked.returncode, 1)
        self.assertNotIn(
            "POST /console/api/v1/applications/app_123/versions/v1/submit",
            self.state.requests,
        )

        allowed = self.run_cli(
            "api",
            "--method",
            "POST",
            "--path",
            "/applications/app_123/versions/v1/submit",
            "--json",
            "{}",
            "--yes",
        )
        self.assertEqual(allowed.returncode, 0, allowed.stderr + allowed.stdout)

    def test_reviews_list_filter_and_mutations(self) -> None:
        listed = self.run_cli(
            "reviews",
            "list",
            "--app-name",
            "com.example.app",
            "--reply-filter",
            "1",
            "--page",
            "2",
        )
        self.assertEqual(listed.returncode, 0, listed.stderr + listed.stdout)
        self.assertTrue(
            any(
                request.startswith("GET /console/api/v1/reviews/list?")
                and "reply_filter=1" in request
                and "page=2" in request
                for request in self.state.requests
            )
        )

        replied = self.run_cli(
            "reviews",
            "reply",
            "--app-name",
            "com.example.app",
            "--review-id",
            "review_1",
            "--content",
            "Thanks for the feedback",
            "--yes",
        )
        self.assertEqual(replied.returncode, 0, replied.stderr + replied.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies["/console/api/v1/reviews/reply"].decode("utf-8")
            ),
            {
                "app_name": "com.example.app",
                "review_id": "review_1",
                "content": "Thanks for the feedback",
            },
        )

        feedback = self.run_cli(
            "reviews",
            "feedback",
            "--app-name",
            "com.example.app",
            "--review-id",
            "review_1",
            "--type",
            "1",
            "--yes",
        )
        self.assertEqual(feedback.returncode, 0, feedback.stderr + feedback.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies[
                    "/console/api/v1/reviews/feedback"
                ].decode("utf-8")
            )["type"],
            1,
        )

    def test_beta_and_account_mutations(self) -> None:
        added = self.run_cli(
            "beta",
            "add-device",
            "--device-sn",
            "ABC123",
            "--remark",
            "test NAS",
            "--yes",
        )
        self.assertEqual(added.returncode, 0, added.stderr + added.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies[
                    "/console/api/v1/me/beta-group/devices"
                ].decode("utf-8")
            ),
            {"device_sn": "ABC123", "remark": "test NAS"},
        )

        password = self.run_cli(
            "account",
            "change-password",
            "--code",
            "123456",
            "--password",
            "NewPass123",
            "--confirm-password",
            "NewPass123",
            "--yes",
        )
        self.assertEqual(password.returncode, 0, password.stderr + password.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies["/console/api/v1/me/password"].decode("utf-8")
            ),
            {
                "code": "123456",
                "password": "NewPass123",
                "confirm_password": "NewPass123",
            },
        )

    def test_poster_and_certificate_multipart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            poster = Path(tmp) / "poster.png"
            poster.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            uploaded = self.run_cli(
                "versions",
                "upload-poster",
                "--app-id",
                "app_123",
                "--version-id",
                "v1",
                "--poster-file",
                str(poster),
                "--language",
                "zh-CN",
                "--size",
                "large",
                "--yes",
            )
            self.assertEqual(uploaded.returncode, 0, uploaded.stderr + uploaded.stdout)
            self.assertTrue(
                any(
                    "language=zh-CN" in request and "size=large" in request
                    for request in self.state.requests
                )
            )
            poster_body = self.state.raw_bodies[
                "/console/api/v1/applications/app_123/versions/v1/posters/upload"
            ]
            self.assertIn(b'name="poster"; filename="poster.png"', poster_body)

            csr = Path(tmp) / "developer.csr"
            csr.write_bytes(b"-----BEGIN CERTIFICATE REQUEST-----\ntest\n")
            issued = self.run_cli(
                "certificate", "issue", "--csr", str(csr), "--yes"
            )
            self.assertEqual(issued.returncode, 0, issued.stderr + issued.stdout)
            csr_body = self.state.raw_bodies["/console/api/v1/me/certificate"]
            self.assertIn(b'name="csr"; filename="developer.csr"', csr_body)

    def test_history_offline_and_review_queue(self) -> None:
        requested = self.run_cli(
            "history",
            "send-offline-code",
            "--app-id",
            "app_123",
            "--version-id",
            "v1",
            "--version-id",
            "v2",
            "--version-id",
            "v1",
            "--yes",
        )
        self.assertEqual(requested.returncode, 0, requested.stderr + requested.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies[
                    "/console/api/v1/applications/app_123/history/verification-codes"
                ].decode("utf-8")
            ),
            {"version_ids": ["v1", "v2"]},
        )

        reviewed = self.run_cli(
            "review-queue",
            "review",
            "--app-id",
            "app_123",
            "--version-id",
            "v1",
            "--decision",
            "approve",
            "--review-note",
            "ok",
            "--yes",
        )
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr + reviewed.stdout)
        self.assertEqual(
            json.loads(
                self.state.raw_bodies[
                    "/console/api/v1/apps/app_123/versions/v1/review"
                ].decode("utf-8")
            ),
            {"decision": "approve", "review_note": "ok"},
        )

    def test_certificate_download_writes_binary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "developer.crt"
            result = self.run_cli(
                "certificate", "download", "--output", str(output)
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertTrue(output.read_bytes().startswith(b"-----BEGIN CERTIFICATE-----"))
            self.assertEqual(self.state.download_count, 1)

    def test_login_can_save_cookie_without_leaking_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cookie_file = Path(tmp) / "cookie.txt"
            result = self.run_cli(
                "--save-cookie-file",
                str(cookie_file),
                "auth",
                "login",
                "--email",
                "dev@example.com",
                "--password",
                "Password123",
                "--captcha-json",
                "{}",
                "--yes",
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            contents = cookie_file.read_text(encoding="utf-8")
            mode = cookie_file.stat().st_mode & 0o777
        self.assertIn("token=abc123", contents)
        self.assertNotIn("token=abc123", result.stdout)
        self.assertEqual(oct(mode), "0o600")

    def test_version_settings_merges_existing_values(self) -> None:
        result = self.run_cli(
            "versions",
            "update-settings",
            "--app-id",
            "app_123",
            "--version-id",
            "v1",
            "--is-beta",
            "--poster-urls-json",
            '{"zh-CN":{"large":["/api/v1/posters/a.png"]}}',
            "--review-note",
            "notes",
            "--yes",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        body = json.loads(
            self.state.raw_bodies[
                "/console/api/v1/applications/app_123/versions/v1/settings"
            ].decode("utf-8")
        )
        self.assertTrue(body["is_beta"])
        self.assertFalse(body["show_maintainer"])
        self.assertEqual(body["review_note"], "notes")
        self.assertIn("zh-CN", body["poster_urls"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
