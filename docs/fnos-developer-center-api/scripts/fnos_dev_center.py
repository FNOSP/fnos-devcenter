#!/usr/bin/env python3
"""Command-line automation for the fnOS developer center console."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import secrets
import socket
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


DEFAULT_BASE_URL = "https://developer.fnnas.com/console/api/v1"
DEFAULT_COOKIE_FILE = Path("~/.config/fnos-dev-center/cookie.txt").expanduser()
FINGERPRINT_BLOCK_SIZE = 512 * 1024
MIN_CHUNK_SIZE = 512 * 1024
MAX_CHUNK_SIZE = 32 * 1024 * 1024
OPEN_VERSION_STATUSES = {"submitted", "reviewing", "processing", "approved"}
SUBMITTABLE_STATUSES = {"draft", "rejected"}
APP_NAME_RE = re.compile(r"^[A-Za-z0-9.-]{5,30}$")
HTTP_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class CliError(RuntimeError):
    pass


class ApiError(CliError):
    def __init__(
        self,
        message: str,
        *,
        code: Optional[int] = None,
        http_status: Optional[int] = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.retryable = retryable


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _domain_matches(host: str, domain: str) -> bool:
    domain = domain.lstrip(".").lower()
    host = host.lower()
    return host == domain or host.endswith("." + domain)


def _parse_cookie_text(text: str, host: str) -> str:
    raw_lines = [line.rstrip("\r\n") for line in text.splitlines() if line.strip()]
    jar_lines: List[Tuple[str, str, str]] = []

    for original in raw_lines:
        line = original
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_") :]
        elif line.startswith("#"):
            continue

        fields = line.split("\t")
        if len(fields) >= 7:
            domain, _flag, path, _secure, _expires, name, value = fields[:7]
            jar_lines.append((domain, path, "{}={}".format(name, value)))

    if jar_lines:
        matched = [
            (path, cookie)
            for domain, path, cookie in jar_lines
            if _domain_matches(host, domain)
        ]
        if not matched:
            raise CliError("Cookie file has no cookies for {}".format(host))
        matched.sort(key=lambda item: len(item[0]), reverse=True)
        return "; ".join(cookie for _path, cookie in matched)

    value = " ".join(line.strip() for line in raw_lines)
    if value.lower().startswith("cookie:"):
        value = value[7:].strip()
    if not value or "=" not in value:
        raise CliError("Cookie file is neither a Netscape cookie jar nor a Cookie header")
    return value


def load_cookie_header(
    cookie_file: Optional[str],
    host: str,
    *,
    allow_missing: bool = False,
) -> str:
    env_cookie = os.environ.get("FNOS_DEV_COOKIE", "").strip()
    if env_cookie:
        if env_cookie.lower().startswith("cookie:"):
            env_cookie = env_cookie[7:].strip()
        if not env_cookie or "=" not in env_cookie:
            raise CliError("FNOS_DEV_COOKIE does not look like a Cookie header")
        return env_cookie

    configured_path = cookie_file or os.environ.get("FNOS_DEV_COOKIE_FILE")
    path = Path(configured_path).expanduser() if configured_path else DEFAULT_COOKIE_FILE
    if str(path) == "-":
        text = sys.stdin.read()
    else:
        if not path.is_file():
            if allow_missing:
                return ""
            raise CliError(
                "Cookie file not found: {}. See the skill documentation.".format(path)
            )
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            log("Warning: {} is readable by other users; use chmod 600.".format(path))
        text = path.read_text(encoding="utf-8")

    if not text.strip() and allow_missing:
        return ""
    return _parse_cookie_text(text, host)


def save_cookie_header(path_value: str, cookie_header: str) -> Path:
    path = Path(path_value).expanduser()
    if str(path) == "-":
        raise CliError("--save-cookie-file cannot be stdout")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    descriptor = os.open(str(temp_path), flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            handle.write(cookie_header.strip() + "\n")
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    os.replace(str(temp_path), str(path))
    os.chmod(str(path), 0o600)
    return path


class ApiClient:
    def __init__(self, base_url: str, cookie_header: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self._cookies = self._parse_cookies(cookie_header)
        self.timeout = timeout
        parsed = urllib.parse.urlsplit(self.base_url)
        self.origin = "{}://{}".format(parsed.scheme, parsed.netloc)
        self.referer = self.origin + "/console/apps"

    @staticmethod
    def _parse_cookies(cookie_header: str) -> Dict[str, str]:
        parsed: Dict[str, str] = {}
        cookie = SimpleCookie()
        try:
            cookie.load(cookie_header)
        except CookieError:
            return parsed
        for name, morsel in cookie.items():
            parsed[name] = morsel.value
        return parsed

    @property
    def cookie_header(self) -> str:
        return "; ".join(
            "{}={}".format(name, value) for name, value in self._cookies.items()
        )

    def _capture_cookies(self, headers: Any) -> None:
        if headers is None or not hasattr(headers, "get_all"):
            return
        for raw_value in headers.get_all("Set-Cookie") or []:
            cookie = SimpleCookie()
            try:
                cookie.load(raw_value)
            except CookieError:
                continue
            for name, morsel in cookie.items():
                max_age = morsel["max-age"]
                try:
                    expired = max_age != "" and int(max_age) <= 0
                except ValueError:
                    expired = False
                if expired:
                    self._cookies.pop(name, None)
                else:
                    self._cookies[name] = morsel.value

    def _url(self, path: str, query: Optional[Dict[str, Any]]) -> str:
        url = self.base_url + path
        if query:
            clean = {key: value for key, value in query.items() if value is not None}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        return url

    def _decode_response(
        self,
        body: bytes,
        *,
        http_status: int,
        method: str,
        path: str,
    ) -> Any:
        if not body:
            if 200 <= http_status < 300:
                return None
            raise ApiError(
                "HTTP {} for {} {}".format(http_status, method, path),
                http_status=http_status,
            )

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            if not 200 <= http_status < 300:
                raise ApiError(
                    "HTTP {} for {} {}".format(http_status, method, path),
                    http_status=http_status,
                )
            raise ApiError(
                "{} {} returned non-JSON content; the session may have expired".format(
                    method, path
                ),
                http_status=http_status,
            )

        if not isinstance(payload, dict):
            raise ApiError("{} {} returned an unexpected response".format(method, path))

        code_value = payload.get("code")
        try:
            code = int(code_value)
        except (TypeError, ValueError):
            code = None

        if not 200 <= http_status < 300 or code != 0:
            mapped_code = code
            if mapped_code is None and http_status == 413:
                mapped_code = 15006
            if mapped_code is None and http_status in (401, 403):
                mapped_code = 10002
            message = payload.get("message") or "HTTP {}".format(http_status)
            raise ApiError(
                str(message),
                code=mapped_code,
                http_status=http_status,
                retryable=http_status >= 500,
            )

        return payload.get("data")

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        raw_body: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: Optional[float] = None,
        accept: str = "application/json",
    ) -> Tuple[bytes, int, Any]:
        body = raw_body
        request_headers = {
            "Accept": accept,
            "Origin": self.origin,
            "Referer": self.referer,
            "User-Agent": "fnos-dev-center-cli/2.0",
        }
        if self.cookie_header:
            request_headers["Cookie"] = self.cookie_header
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if headers:
            request_headers.update(headers)

        request = urllib.request.Request(
            self._url(path, query),
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(
                request, timeout=timeout if timeout is not None else self.timeout
            ) as response:
                response_body = response.read()
                self._capture_cookies(response.headers)
                return response_body, response.status, response.headers
        except urllib.error.HTTPError as exc:
            response_body = exc.read()
            self._capture_cookies(exc.headers)
            return response_body, exc.code, exc.headers
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ApiError(
                "Network error for {} {}: {}".format(method, path, reason),
                retryable=True,
            )

    def request(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        raw_body: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        response_body, response_status, _response_headers = self.request_raw(
            method,
            path,
            query=query,
            json_body=json_body,
            raw_body=raw_body,
            headers=headers,
            timeout=timeout,
        )
        return self._decode_response(
            response_body,
            http_status=response_status,
            method=method,
            path=path,
        )

    def get(self, path: str, query: Optional[Dict[str, Any]] = None) -> Any:
        return self.request("GET", path, query=query)

    def post(
        self,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Any:
        return self.request("POST", path, json_body=json_body)

    def put_chunk(self, upload_id: str, index: int, data: bytes, sha256: str) -> Any:
        path = "/applications/uploads/{}/chunks/{}".format(
            urllib.parse.quote(upload_id, safe=""), index
        )
        return self.request(
            "PUT",
            path,
            raw_body=data,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Chunk-SHA256": sha256,
            },
            timeout=120.0,
        )


def calculate_fingerprint(path: Path) -> Tuple[str, int]:
    size = path.stat().st_size
    if size <= 0:
        raise CliError("FPK is empty: {}".format(path))

    state = bytes(32)
    with path.open("rb") as package:
        while True:
            block = package.read(FINGERPRINT_BLOCK_SIZE)
            if not block:
                break
            block_hash = hashlib.sha256(block).digest()
            state = hashlib.sha256(state + block_hash).digest()
    return state.hex(), size


def _quote_segment(value: Any) -> str:
    return urllib.parse.quote(str(value), safe="")


def _extract_id(data: Any, *keys: str) -> str:
    if not isinstance(data, dict):
        raise CliError("API response does not contain an object")
    for key in keys:
        value = data.get(key)
        if value:
            return str(value)
    raise CliError("API response is missing one of: {}".format(", ".join(keys)))


def _state_error(task: Dict[str, Any]) -> CliError:
    state = task.get("state")
    stage = task.get("stage")
    code = task.get("error_code")
    reason = task.get("error_reason") or "upload stopped"
    return CliError(
        "Upload ended with state={}, stage={}, error_code={}, reason={}".format(
            state, stage, code, reason
        )
    )


def _validate_chunk_config(task: Dict[str, Any], file_size: int) -> Tuple[int, int, Set[int]]:
    try:
        chunk_size = int(task["chunk_size"])
        total_chunks = int(task["total_chunks"])
    except (KeyError, TypeError, ValueError):
        raise CliError("Upload response has invalid chunk_size or total_chunks")

    if not (MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE):
        raise CliError("Server chunk_size is outside 512 KiB to 32 MiB: {}".format(chunk_size))
    if chunk_size % MIN_CHUNK_SIZE != 0:
        raise CliError("Server chunk_size is not a multiple of 512 KiB: {}".format(chunk_size))

    expected_chunks = (file_size + chunk_size - 1) // chunk_size
    if total_chunks != expected_chunks:
        raise CliError(
            "Server total_chunks={} does not match file calculation={}".format(
                total_chunks, expected_chunks
            )
        )

    uploaded: Set[int] = set()
    for value in task.get("uploaded") or []:
        try:
            index = int(value)
        except (TypeError, ValueError):
            raise CliError("Server returned an invalid uploaded chunk index: {!r}".format(value))
        if 0 <= index < total_chunks:
            uploaded.add(index)
    return chunk_size, total_chunks, uploaded


def _wait_for_chunk_receive(
    client: ApiClient,
    upload_id: str,
    wait_timeout: float,
    poll_interval: float,
) -> Dict[str, Any]:
    end_at = time.monotonic() + wait_timeout
    path = "/applications/uploads/{}".format(_quote_segment(upload_id))
    while True:
        task = client.get(path)
        if not isinstance(task, dict):
            raise CliError("Upload query did not return an object")
        state = task.get("state")
        stage = task.get("stage")
        if state == "succeeded":
            return task
        if state != "running":
            raise _state_error(task)
        if stage == "chunk_receive":
            return task
        if time.monotonic() >= end_at:
            raise CliError(
                "Timed out waiting for upload chunks; upload_id={}, stage={}, queue={}".format(
                    upload_id, stage, task.get("queue_position")
                )
            )
        log(
            "Waiting for upload: state={} stage={} queue={}".format(
                state, stage, task.get("queue_position")
            )
        )
        time.sleep(poll_interval)


def _wait_for_upload_success(
    client: ApiClient,
    upload_id: str,
    wait_timeout: float,
    poll_interval: float,
) -> Dict[str, Any]:
    end_at = time.monotonic() + wait_timeout
    path = "/applications/uploads/{}".format(_quote_segment(upload_id))
    last_signature = None
    while True:
        task = client.get(path)
        if not isinstance(task, dict):
            raise CliError("Upload query did not return an object")
        signature = (
            task.get("state"),
            task.get("stage"),
            task.get("uploaded_chunks"),
            task.get("upload_bytes"),
        )
        if signature != last_signature:
            log(
                "Upload processing: state={} stage={} chunks={}/{} bytes={}".format(
                    task.get("state"),
                    task.get("stage"),
                    task.get("uploaded_chunks"),
                    task.get("total_chunks"),
                    task.get("upload_bytes"),
                )
            )
            last_signature = signature
        if task.get("state") == "succeeded":
            return task
        if task.get("state") != "running":
            raise _state_error(task)
        if time.monotonic() >= end_at:
            raise CliError(
                "Timed out waiting for upload processing; upload_id={}".format(upload_id)
            )
        time.sleep(poll_interval)


def _upload_one_chunk(
    client: ApiClient,
    upload_id: str,
    path: Path,
    index: int,
    chunk_size: int,
    file_size: int,
    max_retries: int,
) -> int:
    offset = index * chunk_size
    length = min(chunk_size, file_size - offset)
    with path.open("rb") as package:
        package.seek(offset)
        data = package.read(length)
    if len(data) != length:
        raise CliError("Short read for chunk {} of {}".format(index, path))
    digest = hashlib.sha256(data).hexdigest()

    attempt = 0
    while True:
        try:
            client.put_chunk(upload_id, index, data, digest)
            return index
        except ApiError as exc:
            if exc.code == 15004 or exc.http_status == 429:
                retry_limit = max_retries
            elif (
                exc.http_status is not None and exc.http_status >= 500
            ) or (exc.http_status is None and exc.retryable):
                retry_limit = min(max_retries, 2)
            else:
                retry_limit = 0
            if attempt >= retry_limit:
                raise
            attempt += 1
            delay = min(2.0 ** (attempt - 1), 5.0)
            log(
                "Retrying chunk {} after {} (attempt {}/{} in {:.1f}s)".format(
                    index, exc, attempt, retry_limit, delay
                )
            )
            time.sleep(delay)


def drive_upload(
    client: ApiClient,
    upload_id: str,
    fpk: Path,
    *,
    wait_timeout: float,
    poll_interval: float,
    concurrency: Optional[int],
    max_retries: int,
) -> Dict[str, Any]:
    file_size = fpk.stat().st_size
    task = _wait_for_chunk_receive(client, upload_id, wait_timeout, poll_interval)
    if task.get("state") == "succeeded":
        return task

    chunk_size, total_chunks, uploaded = _validate_chunk_config(task, file_size)
    requested_concurrency = (
        concurrency
        or task.get("developer_chunk_concurrency")
        or task.get("chunks_per_package")
        or 2
    )
    try:
        worker_count = int(requested_concurrency)
    except (TypeError, ValueError):
        worker_count = 2
    worker_count = max(1, min(worker_count, 64))

    missing = [index for index in range(total_chunks) if index not in uploaded]
    log(
        "Uploading {} of {} chunks with concurrency {}".format(
            len(missing), total_chunks, worker_count
        )
    )

    completed = 0
    if missing:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = {
                executor.submit(
                    _upload_one_chunk,
                    client,
                    upload_id,
                    fpk,
                    index,
                    chunk_size,
                    file_size,
                    max_retries,
                ): index
                for index in missing
            }
            try:
                for future in as_completed(futures):
                    future.result()
                    completed += 1
                    log("Chunk progress: {}/{}".format(completed, len(missing)))
            except Exception:
                for future in futures:
                    future.cancel()
                raise

    log("Completing upload {}".format(upload_id))
    client.post(
        "/applications/uploads/{}/complete".format(_quote_segment(upload_id)),
        json_body={},
    )
    return _wait_for_upload_success(client, upload_id, wait_timeout, poll_interval)


def _app_name(value: str) -> str:
    if not APP_NAME_RE.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "app name must be 5-30 characters using letters, digits, dot, or hyphen"
        )
    return value


def _require_yes(args: argparse.Namespace, action: str) -> None:
    if not args.yes:
        raise CliError("{} changes remote state; rerun with --yes".format(action))


def _make_client(args: argparse.Namespace, *, require_cookie: bool = True) -> ApiClient:
    parsed = urllib.parse.urlsplit(args.base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise CliError("Invalid --base-url: {}".format(args.base_url))
    cookie = load_cookie_header(
        args.cookie_file,
        parsed.hostname,
        allow_missing=not require_cookie,
    )
    if require_cookie and not cookie:
        raise CliError("A non-empty developer center Cookie is required")
    client = ApiClient(args.base_url, cookie, args.timeout)
    args._client = client
    return client


def _apps_page(
    client: ApiClient,
    *,
    keyword: Optional[str],
    status: Optional[str],
    page: int,
    page_size: int,
) -> Any:
    return client.get(
        "/applications",
        {
            "keyword": keyword or "",
            "status": status,
            "page": page,
            "page_size": page_size,
        },
    )


def _all_apps(
    client: ApiClient,
    *,
    keyword: Optional[str] = None,
    status: Optional[str] = None,
    page_size: int = 100,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    page = 1
    total: Optional[int] = None
    while True:
        data = _apps_page(
            client,
            keyword=keyword,
            status=status,
            page=page,
            page_size=page_size,
        )
        if not isinstance(data, dict):
            raise CliError("Application list response is not an object")
        items = data.get("list") or []
        if not isinstance(items, list):
            raise CliError("Application list data.list is not an array")
        found.extend(item for item in items if isinstance(item, dict))
        if total is None:
            try:
                total = int(data.get("total", 0))
            except (TypeError, ValueError):
                total = None
        if not items or (total is not None and len(found) >= total):
            break
        if limit is not None and len(found) >= limit:
            break
        page += 1
    return found[:limit] if limit is not None else found


def _find_app(client: ApiClient, package_name: str) -> Dict[str, Any]:
    matches = [
        app
        for app in _all_apps(client, keyword=package_name)
        if app.get("package_name") == package_name
    ]
    if not matches:
        raise CliError("No application found for package name {}".format(package_name))
    if len(matches) > 1:
        raise CliError("Multiple applications use package name {}".format(package_name))
    return matches[0]


def _app_preflight(client: ApiClient, app_id: str) -> Dict[str, Any]:
    app = client.get("/applications/{}".format(_quote_segment(app_id)))
    if not isinstance(app, dict):
        raise CliError("Application detail response is not an object")
    return app


def _create_upload(
    client: ApiClient,
    *,
    app_id: str,
    fpk: Path,
    fingerprint: str,
    size: int,
    batch_id: str,
) -> Dict[str, Any]:
    data = client.post(
        "/applications/uploads",
        json_body={
            "filename": fpk.name,
            "size": size,
            "fingerprint": fingerprint,
            "batch_id": batch_id,
            "application_id": app_id,
        },
    )
    if not isinstance(data, dict):
        raise CliError("Upload creation response is not an object")
    return data


def _summarize_version(
    client: ApiClient,
    app_id: str,
    version_id: str,
) -> Optional[Dict[str, Any]]:
    try:
        data = client.get(
            "/applications/{}/versions/{}".format(
                _quote_segment(app_id), _quote_segment(version_id)
            )
        )
    except ApiError as exc:
        log("Warning: version detail lookup failed: {}".format(exc))
        return None
    if not isinstance(data, dict):
        return None
    keys = (
        "id",
        "application_id",
        "version",
        "platform",
        "status",
        "is_beta",
        "package_file",
        "package_size",
        "min_os",
    )
    return {key: data.get(key) for key in keys if key in data}


def command_whoami(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/me")


def command_list_apps(args: argparse.Namespace) -> Any:
    client = _make_client(args)
    apps = _all_apps(
        client,
        keyword=args.keyword,
        status=args.status,
        page_size=args.page_size,
        limit=args.limit,
    )
    return {"list": apps, "count": len(apps)}


def command_find_app(args: argparse.Namespace) -> Any:
    return _find_app(_make_client(args), args.app_name)


def command_create_app(args: argparse.Namespace) -> Any:
    _require_yes(args, "Creating an application")
    client = _make_client(args)
    check = client.get("/applications/creation-check")
    log("Creation check passed")
    data = client.post(
        "/applications",
        json_body={"name": args.name, "appName": args.app_name},
    )
    app_id = _extract_id(data, "id", "application_id")
    log("Created application {}".format(app_id))
    return {"creation_check": check, "application": data, "application_id": app_id}


def _upload_for_app(
    args: argparse.Namespace,
    client: ApiClient,
    app_id: str,
    *,
    upload_id: Optional[str] = None,
) -> Any:
    fpk = Path(args.fpk).expanduser().resolve()
    if not fpk.is_file():
        raise CliError("FPK not found: {}".format(fpk))
    if fpk.suffix.lower() != ".fpk":
        raise CliError("Expected an .fpk file: {}".format(fpk))

    app = _app_preflight(client, app_id)
    if upload_id is None:
        blocked = [
            version
            for version in (app.get("versions") or [])
            if isinstance(version, dict)
            and version.get("status") in OPEN_VERSION_STATUSES
        ]
        if blocked and not args.ignore_open_versions:
            descriptions = ", ".join(
                "{}({})".format(
                    version.get("version") or version.get("id"),
                    version.get("status"),
                )
                for version in blocked
            )
            raise CliError(
                "Application has open versions: {}. Resolve them or use "
                "--ignore-open-versions.".format(descriptions)
            )

    batch_id = args.batch_id or "batch_" + secrets.token_hex(8)
    if upload_id:
        task = client.get("/applications/uploads/{}".format(_quote_segment(upload_id)))
        if not isinstance(task, dict):
            raise CliError("Upload query did not return an object")
        task_app_id = task.get("application_id")
        if task_app_id and str(task_app_id) != app_id:
            raise CliError(
                "Upload {} belongs to {}, not {}".format(upload_id, task_app_id, app_id)
            )
    else:
        log("Calculating fingerprint for {}".format(fpk))
        fingerprint, size = calculate_fingerprint(fpk)
        task = _create_upload(
            client,
            app_id=app_id,
            fpk=fpk,
            fingerprint=fingerprint,
            size=size,
            batch_id=batch_id,
        )
        upload_id = _extract_id(task, "upload_id", "id")
        log("Created upload task {}".format(upload_id))

    final = drive_upload(
        client,
        upload_id,
        fpk,
        wait_timeout=args.wait_timeout,
        poll_interval=args.poll_interval,
        concurrency=args.concurrency,
        max_retries=args.max_retries,
    )
    version_id = _extract_id(final, "version_uid", "version_id")
    version = _summarize_version(client, app_id, version_id)
    return {
        "application_id": app_id,
        "upload_id": upload_id,
        "batch_id": final.get("batch_id") or batch_id,
        "version_id": version_id,
        "version": version,
    }


def command_upload(args: argparse.Namespace) -> Any:
    _require_yes(args, "Uploading an FPK")
    client = _make_client(args)
    return _upload_for_app(args, client, args.app_id)


def command_resume_upload(args: argparse.Namespace) -> Any:
    _require_yes(args, "Resuming an upload")
    client = _make_client(args)
    task = client.get("/applications/uploads/{}".format(_quote_segment(args.upload_id)))
    if not isinstance(task, dict):
        raise CliError("Upload query did not return an object")
    app_id = task.get("application_id")
    if not app_id:
        raise CliError("Upload task does not contain application_id")
    return _upload_for_app(
        args,
        client,
        str(app_id),
        upload_id=args.upload_id,
    )


def command_submit(args: argparse.Namespace) -> Any:
    _require_yes(args, "Submitting a version for review")
    note = args.review_note.strip()
    if not note:
        raise CliError("--review-note cannot be empty")
    if len(note) > 500:
        raise CliError("--review-note cannot exceed 500 characters")

    version_ids: List[str] = []
    for value in args.version_id:
        if value not in version_ids:
            version_ids.append(value)
    if not version_ids:
        raise CliError("At least one --version-id is required")

    client = _make_client(args)
    statuses = {}
    for version_id in version_ids:
        version = client.get(
            "/applications/{}/versions/{}".format(
                _quote_segment(args.app_id), _quote_segment(version_id)
            )
        )
        if not isinstance(version, dict):
            raise CliError("Version {} detail is not an object".format(version_id))
        status = version.get("status")
        statuses[version_id] = status
        if status not in SUBMITTABLE_STATUSES:
            raise CliError(
                "Version {} has status {}; only draft or rejected can be submitted".format(
                    version_id, status
                )
            )

    data = client.post(
        "/applications/{}/versions/{}/submit".format(
            _quote_segment(args.app_id), _quote_segment(version_ids[0])
        ),
        json_body={"review_note": note, "version_ids": version_ids},
    )
    return {"version_ids": version_ids, "previous_statuses": statuses, "version": data}


def command_publish(args: argparse.Namespace) -> Any:
    _require_yes(args, "Publishing a version")
    client = _make_client(args)
    path = "/applications/{}/versions/{}".format(
        _quote_segment(args.app_id), _quote_segment(args.version_id)
    )
    version = client.get(path)
    if not isinstance(version, dict):
        raise CliError("Version detail response is not an object")
    if version.get("status") != "approved":
        raise CliError(
            "Version status is {}; only approved versions can be published".format(
                version.get("status")
            )
        )
    data = client.post(path + "/publish")
    return {"application_id": args.app_id, "version_id": args.version_id, "version": data}


def _load_json_input(
    inline_value: Optional[str],
    file_value: Optional[str],
    label: str,
    *,
    default: Any = None,
) -> Any:
    if inline_value is not None and file_value is not None:
        raise CliError("{} accepts either inline JSON or a file, not both".format(label))
    if file_value is not None:
        path = Path(file_value).expanduser()
        if not path.is_file():
            raise CliError("{} file not found: {}".format(label, path))
        text = path.read_text(encoding="utf-8")
    elif inline_value is not None:
        text = inline_value
    else:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliError("{} is not valid JSON: {}".format(label, exc))


def _load_json_object(
    inline_value: Optional[str],
    file_value: Optional[str],
    label: str,
    *,
    default: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    value = _load_json_input(
        inline_value,
        file_value,
        label,
        default={} if default is None else default,
    )
    if not isinstance(value, dict):
        raise CliError("{} must be a JSON object".format(label))
    return value


def _captcha_payload(args: argparse.Namespace) -> Any:
    return _load_json_input(
        getattr(args, "captcha_json", None),
        getattr(args, "captcha_file", None),
        "captcha",
        default={},
    )


def _json_scalar(value: str) -> Any:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return value
    if isinstance(parsed, (dict, list)):
        raise argparse.ArgumentTypeError("expected a JSON scalar")
    return parsed


def _parse_header(value: str) -> Tuple[str, str]:
    name, separator, header_value = value.partition(":")
    if not separator or not name.strip():
        raise argparse.ArgumentTypeError("header must use NAME: VALUE")
    return name.strip(), header_value.strip()


def _parse_query(value: str) -> Tuple[str, str]:
    name, separator, query_value = value.partition("=")
    if not separator or not name:
        raise argparse.ArgumentTypeError("query must use KEY=VALUE")
    return name, query_value


def _read_binary_file(path_value: str, label: str) -> Tuple[Path, bytes]:
    path = Path(path_value).expanduser().resolve()
    if not path.is_file():
        raise CliError("{} not found: {}".format(label, path))
    return path, path.read_bytes()


def _multipart_file(
    field: str,
    path: Path,
    *,
    content_type: Optional[str] = None,
) -> Tuple[bytes, Dict[str, str]]:
    boundary = "----fnos-dev-center-{}".format(secrets.token_hex(16))
    content_type = content_type or mimetypes.guess_type(path.name)[0]
    content_type = content_type or "application/octet-stream"
    safe_name = path.name.replace('"', "_").replace("\r", "_").replace("\n", "_")
    prefix = (
        "--{boundary}\r\n"
        'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        "Content-Type: {content_type}\r\n\r\n"
    ).format(
        boundary=boundary,
        field=field,
        filename=safe_name,
        content_type=content_type,
    ).encode("utf-8")
    body = prefix + path.read_bytes() + "\r\n--{}--\r\n".format(boundary).encode("ascii")
    return body, {
        "Content-Type": "multipart/form-data; boundary={}".format(boundary),
    }


def _unique_values(values: Optional[Sequence[str]]) -> List[str]:
    result: List[str] = []
    for value in values or []:
        if value not in result:
            result.append(value)
    return result


def _as_bool(value: Any) -> bool:
    return bool(value)


def _write_private_output(path_value: str, data: bytes) -> Path:
    path = Path(path_value).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def command_api(args: argparse.Namespace) -> Any:
    method = args.method.upper()
    if method in HTTP_WRITE_METHODS:
        _require_yes(args, "Calling {} {}".format(method, args.path))
    if not args.path.startswith("/"):
        raise CliError("--path must begin with /")
    json_body = _load_json_input(args.json, args.json_file, "--json")
    raw_body = None
    if args.data_file:
        _path, raw_body = _read_binary_file(args.data_file, "Request body")
    if json_body is not None and raw_body is not None:
        raise CliError("Use either JSON or --data-file, not both")
    headers = dict(args.header or [])
    if args.content_type:
        headers["Content-Type"] = args.content_type
    query = dict(args.query or [])
    client = _make_client(args, require_cookie=not args.allow_empty_cookie)
    body, status, response_headers = client.request_raw(
        method,
        args.path,
        query=query,
        json_body=json_body,
        raw_body=raw_body,
        headers=headers,
        accept=args.accept,
    )
    content_type = (
        response_headers.get("Content-Type", "")
        if response_headers is not None
        else ""
    )
    if args.output:
        saved = _write_private_output(args.output, body)
        if status < 200 or status >= 300:
            raise ApiError(
                "HTTP {} for {} {}".format(status, method, args.path),
                http_status=status,
            )
        return {
            "http_status": status,
            "content_type": content_type,
            "output": str(saved),
            "size": len(body),
        }
    try:
        parsed_body: Any = json.loads(body.decode("utf-8")) if body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        if status < 200 or status >= 300:
            raise ApiError(
                "HTTP {} for {} {}".format(status, method, args.path),
                http_status=status,
            )
        try:
            parsed_body = body.decode("utf-8")
        except UnicodeDecodeError:
            raise CliError("Binary response requires --output")
    decoded_data = None
    if isinstance(parsed_body, dict) and "code" in parsed_body:
        decoded_data = client._decode_response(
            body,
            http_status=status,
            method=method,
            path=args.path,
        )
    elif status < 200 or status >= 300:
        raise ApiError(
            "HTTP {} for {} {}".format(status, method, args.path),
            http_status=status,
        )
    return {
        "http_status": status,
        "content_type": content_type,
        "body": parsed_body,
        "data": decoded_data,
    }


def command_apps_list(args: argparse.Namespace) -> Any:
    client = _make_client(args)
    if args.page is not None:
        return client.get(
            "/applications",
            {
                "keyword": args.keyword or "",
                "status": args.status,
                "page": args.page,
                "page_size": args.page_size,
            },
        )
    apps = _all_apps(
        client,
        keyword=args.keyword,
        status=args.status,
        page_size=args.page_size,
        limit=args.limit,
    )
    return {"list": apps, "count": len(apps)}


def command_apps_creation_check(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/applications/creation-check")


def command_apps_get(args: argparse.Namespace) -> Any:
    return _app_preflight(_make_client(args), args.app_id)


def command_apps_delete(args: argparse.Namespace) -> Any:
    _require_yes(args, "Deleting an application")
    data = _make_client(args).request(
        "DELETE", "/applications/{}".format(_quote_segment(args.app_id))
    )
    return {"application_id": args.app_id, "result": data}


def command_versions_get(args: argparse.Namespace) -> Any:
    return _make_client(args).get(
        "/applications/{}/versions/{}".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        )
    )


def command_versions_create(args: argparse.Namespace) -> Any:
    _require_yes(args, "Creating version metadata")
    body = {
        "display_name": args.display_name,
        "platform": args.platform,
        "version": args.version,
        "package_file": args.package_file,
        "package_size": args.package_size,
        "min_os": args.min_os,
        "description": args.description,
        "highlights": _unique_values(args.highlight),
        "change_log": _unique_values(args.change_log),
    }
    return _make_client(args).post(
        "/applications/{}/versions".format(_quote_segment(args.app_id)),
        json_body=body,
    )


def _tri_state(args: argparse.Namespace, positive: str, negative: str) -> Optional[bool]:
    if getattr(args, positive):
        return True
    if getattr(args, negative):
        return False
    return None


def command_versions_update_settings(args: argparse.Namespace) -> Any:
    _require_yes(args, "Updating version settings")
    client = _make_client(args)
    path = "/applications/{}/versions/{}/settings".format(
        _quote_segment(args.app_id), _quote_segment(args.version_id)
    )
    supplied = _load_json_input(
        args.settings_json, args.settings_file, "--settings-json"
    )
    if supplied is not None:
        body = _load_json_object(
            args.settings_json, args.settings_file, "--settings-json"
        )
    else:
        version = client.get(
            "/applications/{}/versions/{}".format(
                _quote_segment(args.app_id), _quote_segment(args.version_id)
            )
        )
        if not isinstance(version, dict):
            raise CliError("Version detail response is not an object")
        body = {
            "is_beta": _as_bool(version.get("is_beta")),
            "show_maintainer": _as_bool(version.get("show_maintainer")),
            "poster_urls": version.get("poster_urls") or {},
            "poster_changes": _as_bool(version.get("poster_changes")),
            "review_note": version.get("review_note") or "",
        }
    is_beta = _tri_state(args, "is_beta", "not_beta")
    show_maintainer = _tri_state(
        args, "show_maintainer", "hide_maintainer"
    )
    poster_changes = _tri_state(
        args, "poster_changes", "no_poster_changes"
    )
    if is_beta is not None:
        body["is_beta"] = is_beta
    if show_maintainer is not None:
        body["show_maintainer"] = show_maintainer
    if poster_changes is not None:
        body["poster_changes"] = poster_changes
    if args.poster_urls_json or args.poster_urls_file:
        body["poster_urls"] = _load_json_object(
            args.poster_urls_json,
            args.poster_urls_file,
            "--poster-urls-json",
        )
    if args.review_note is not None:
        body["review_note"] = args.review_note
    return client.request("PUT", path, json_body=body)


def command_versions_upload_poster(args: argparse.Namespace) -> Any:
    _require_yes(args, "Uploading a store screenshot")
    path, _data = _read_binary_file(args.poster_file, "Poster")
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
        raise CliError("Poster must be a JPEG or PNG file")
    body, headers = _multipart_file("poster", path)
    return _make_client(args).request(
        "POST",
        "/applications/{}/versions/{}/posters/upload".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        ),
        query={"language": args.language, "size": args.size},
        raw_body=body,
        headers=headers,
        timeout=3600.0,
    )


def command_versions_save_posters(args: argparse.Namespace) -> Any:
    _require_yes(args, "Saving poster URLs")
    poster_urls = _load_json_object(
        args.poster_urls_json, args.poster_urls_file, "--poster-urls-json"
    )
    return _make_client(args).request(
        "PUT",
        "/applications/{}/versions/{}/posters".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        ),
        json_body={"poster_urls": poster_urls},
    )


def command_versions_revert_posters(args: argparse.Namespace) -> Any:
    _require_yes(args, "Reverting poster changes")
    return _make_client(args).post(
        "/applications/{}/versions/{}/posters/revert".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        )
    )


def command_versions_withdraw(args: argparse.Namespace) -> Any:
    _require_yes(args, "Withdrawing a submitted version")
    return _make_client(args).post(
        "/applications/{}/versions/{}/withdraw".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        )
    )


def command_versions_unpublish(args: argparse.Namespace) -> Any:
    _require_yes(args, "Unpublishing a version")
    return _make_client(args).post(
        "/applications/{}/versions/{}/unpublish".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        )
    )


def command_versions_delete(args: argparse.Namespace) -> Any:
    _require_yes(args, "Deleting a version")
    data = _make_client(args).request(
        "DELETE",
        "/applications/{}/versions/{}".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        ),
    )
    return {"application_id": args.app_id, "version_id": args.version_id, "result": data}


def command_versions_legacy_upload(args: argparse.Namespace) -> Any:
    _require_yes(args, "Uploading a legacy FPK")
    path, _data = _read_binary_file(args.fpk, "FPK")
    if path.suffix.lower() != ".fpk":
        raise CliError("Expected an .fpk file: {}".format(path))
    body, headers = _multipart_file(
        "package", path, content_type="application/octet-stream"
    )
    return _make_client(args).request(
        "POST",
        "/applications/versions/upload",
        query={"batch_id": args.batch_id} if args.batch_id else None,
        raw_body=body,
        headers=headers,
        timeout=3600.0,
    )


def command_uploads_list(args: argparse.Namespace) -> Any:
    return _make_client(args).get(
        "/applications/uploads", {"application_id": args.app_id}
    )


def command_uploads_start(args: argparse.Namespace) -> Any:
    _require_yes(args, "Creating an upload task")
    fpk = Path(args.fpk).expanduser().resolve()
    if not fpk.is_file():
        raise CliError("FPK not found: {}".format(fpk))
    fingerprint, size = calculate_fingerprint(fpk)
    return _create_upload(
        _make_client(args),
        app_id=args.app_id,
        fpk=fpk,
        fingerprint=fingerprint,
        size=size,
        batch_id=args.batch_id or "batch_" + secrets.token_hex(8),
    )


def command_uploads_status(args: argparse.Namespace) -> Any:
    return _make_client(args).get(
        "/applications/uploads/{}".format(_quote_segment(args.upload_id))
    )


def command_uploads_chunk(args: argparse.Namespace) -> Any:
    _require_yes(args, "Uploading an FPK chunk")
    fpk = Path(args.fpk).expanduser().resolve()
    if not fpk.is_file():
        raise CliError("FPK not found: {}".format(fpk))
    client = _make_client(args)
    task = client.get(
        "/applications/uploads/{}".format(_quote_segment(args.upload_id))
    )
    if not isinstance(task, dict):
        raise CliError("Upload query did not return an object")
    chunk_size, total_chunks, _uploaded = _validate_chunk_config(
        task, fpk.stat().st_size
    )
    if not 0 <= args.index < total_chunks:
        raise CliError(
            "Chunk index must be between 0 and {}".format(total_chunks - 1)
        )
    _upload_one_chunk(
        client,
        args.upload_id,
        fpk,
        args.index,
        chunk_size,
        fpk.stat().st_size,
        args.max_retries,
    )
    return {"upload_id": args.upload_id, "index": args.index, "state": "uploaded"}


def command_uploads_complete(args: argparse.Namespace) -> Any:
    _require_yes(args, "Completing an upload task")
    return _make_client(args).post(
        "/applications/uploads/{}/complete".format(
            _quote_segment(args.upload_id)
        ),
        json_body={},
    )


def command_uploads_cancel(args: argparse.Namespace) -> Any:
    _require_yes(args, "Canceling an upload task")
    data = _make_client(args).request(
        "DELETE",
        "/applications/uploads/{}".format(_quote_segment(args.upload_id)),
        timeout=60.0,
    )
    return {"upload_id": args.upload_id, "result": data}


def command_history_list(args: argparse.Namespace) -> Any:
    return _make_client(args).get(
        "/applications/{}/history".format(_quote_segment(args.app_id))
    )


def command_history_send_offline_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending an offline verification code")
    version_ids = _unique_values(args.version_id)
    if not version_ids:
        raise CliError("At least one --version-id is required")
    data = _make_client(args).post(
        "/applications/{}/history/verification-codes".format(
            _quote_segment(args.app_id)
        ),
        json_body={"version_ids": version_ids},
    )
    return {"version_ids": version_ids, "result": data}


def command_history_offline(args: argparse.Namespace) -> Any:
    _require_yes(args, "Taking published versions offline")
    version_ids = _unique_values(args.version_id)
    if not version_ids:
        raise CliError("At least one --version-id is required")
    data = _make_client(args).post(
        "/applications/{}/history/offline".format(_quote_segment(args.app_id)),
        json_body={"version_ids": version_ids, "code": args.code},
    )
    return {"version_ids": version_ids, "result": data}


def command_reviews_list(args: argparse.Namespace) -> Any:
    return _make_client(args).get(
        "/reviews/list",
        {
            "app_name": args.app_name,
            "page": args.page,
            "page_size": args.page_size,
            "reply_filter": args.reply_filter,
        },
    )


def command_reviews_reply(args: argparse.Namespace) -> Any:
    _require_yes(args, "Replying to a review")
    content = args.content.strip()
    if not content:
        raise CliError("--content cannot be empty")
    if len(content) > 500:
        raise CliError("--content cannot exceed 500 characters")
    data = _make_client(args).post(
        "/reviews/reply",
        json_body={
            "app_name": args.app_name,
            "review_id": args.review_id,
            "content": content,
        },
    )
    return {"review_id": args.review_id, "result": data}


def command_reviews_feedback(args: argparse.Namespace) -> Any:
    _require_yes(args, "Saving review feedback")
    data = _make_client(args).post(
        "/reviews/feedback",
        json_body={
            "app_name": args.app_name,
            "review_id": args.review_id,
            "type": args.feedback_type,
        },
    )
    return {"review_id": args.review_id, "result": data}


def command_review_queue_list(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/apps/review-queue")


def command_review_queue_review(args: argparse.Namespace) -> Any:
    _require_yes(args, "Submitting a review decision")
    return _make_client(args).post(
        "/apps/{}/versions/{}/review".format(
            _quote_segment(args.app_id), _quote_segment(args.version_id)
        ),
        json_body={
            "decision": args.decision,
            "review_note": args.review_note or "",
        },
    )


def command_certificate_get(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/me/certificate")


def command_certificate_events(args: argparse.Namespace) -> Any:
    data = _make_client(args).get("/me/certificate/events")
    if isinstance(data, dict):
        return data.get("list") or []
    return data


def command_certificate_issue(args: argparse.Namespace) -> Any:
    _require_yes(args, "Issuing a developer certificate")
    path, _data = _read_binary_file(args.csr, "CSR")
    if path.suffix.lower() != ".csr":
        raise CliError("Expected a .csr file")
    body, headers = _multipart_file(
        "csr", path, content_type="application/pkcs10"
    )
    return _make_client(args).request(
        "POST",
        "/me/certificate",
        raw_body=body,
        headers=headers,
        timeout=3600.0,
    )


def command_certificate_revoke(args: argparse.Namespace) -> Any:
    _require_yes(args, "Revoking the developer certificate")
    return _make_client(args).post("/me/certificate/revoke")


def command_certificate_download(args: argparse.Namespace) -> Any:
    client = _make_client(args)
    body, status, headers = client.request_raw(
        "GET",
        "/me/certificate/download",
        accept="application/octet-stream",
    )
    content_type = headers.get("Content-Type", "") if headers is not None else ""
    if "json" in content_type.lower():
        client._decode_response(
            body,
            http_status=status,
            method="GET",
            path="/me/certificate/download",
        )
        raise CliError("Certificate download returned JSON instead of a certificate")
    if status < 200 or status >= 300:
        raise ApiError(
            "HTTP {} for GET /me/certificate/download".format(status),
            http_status=status,
        )
    saved = _write_private_output(args.output, body)
    return {"output": str(saved), "size": len(body), "content_type": content_type}


def command_beta_get(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/me/beta-group")


def command_beta_add_device(args: argparse.Namespace) -> Any:
    _require_yes(args, "Adding a test device")
    return _make_client(args).post(
        "/me/beta-group/devices",
        json_body={"device_sn": args.device_sn, "remark": args.remark or ""},
    )


def command_beta_update_device(args: argparse.Namespace) -> Any:
    _require_yes(args, "Updating a test device")
    data = _make_client(args).request(
        "PUT",
        "/me/beta-group/devices/{}".format(_quote_segment(args.device_id)),
        json_body={"remark": args.remark},
    )
    return {"device_id": args.device_id, "result": data}


def command_beta_delete_device(args: argparse.Namespace) -> Any:
    _require_yes(args, "Removing a test device")
    data = _make_client(args).request(
        "DELETE",
        "/me/beta-group/devices/{}".format(_quote_segment(args.device_id)),
    )
    return {"device_id": args.device_id, "result": data}


def command_beta_bind_app(args: argparse.Namespace) -> Any:
    _require_yes(args, "Binding a beta app")
    data = _make_client(args).post(
        "/me/beta-group/apps", json_body={"app_name": args.app_name}
    )
    return {"app_name": args.app_name, "result": data}


def command_beta_unbind_app(args: argparse.Namespace) -> Any:
    _require_yes(args, "Unbinding a beta app")
    data = _make_client(args).request(
        "DELETE",
        "/me/beta-group/apps/{}".format(_quote_segment(args.app_name)),
    )
    return {"app_name": args.app_name, "result": data}


def command_account_get(args: argparse.Namespace) -> Any:
    return _make_client(args).get("/me")


def command_account_send_phone_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending an account phone verification code")
    data = _make_client(args).post(
        "/me/phone/verification-codes", json_body={"phone": args.phone}
    )
    return {"phone": args.phone, "result": data}


def command_account_change_phone(args: argparse.Namespace) -> Any:
    _require_yes(args, "Changing the emergency phone")
    data = _make_client(args).post(
        "/me/phone", json_body={"phone": args.phone, "code": args.code}
    )
    return {"result": data}


def command_account_send_email_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending an account email verification code")
    data = _make_client(args).post(
        "/me/email/verification-codes", json_body={"email": args.email}
    )
    return {"email": args.email, "result": data}


def command_account_change_email(args: argparse.Namespace) -> Any:
    _require_yes(args, "Changing the sign-in email")
    client = _make_client(args)
    data = client.post(
        "/me/email", json_body={"email": args.email, "code": args.code}
    )
    return {"result": data, "account": client.get("/me")}


def command_account_send_password_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending a password verification code")
    return _make_client(args).post("/me/password/verification-codes")


def command_account_change_password(args: argparse.Namespace) -> Any:
    _require_yes(args, "Changing the sign-in password")
    if args.password != args.confirm_password:
        raise CliError("--password and --confirm-password do not match")
    return _make_client(args).post(
        "/me/password",
        json_body={
            "code": args.code,
            "password": args.password,
            "confirm_password": args.confirm_password,
        },
    )


def command_auth_config(args: argparse.Namespace) -> Any:
    return _make_client(args, require_cookie=False).get("/human-verification/config")


def command_auth_register_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending a developer registration code")
    return _make_client(args, require_cookie=False).post(
        "/verification-codes",
        json_body={
            "email": args.email,
            "purpose": "create_developer",
            "captcha": _captcha_payload(args),
        },
    )


def command_developer_config(args: argparse.Namespace) -> Any:
    return _make_client(args, require_cookie=False).get(
        "/developer-applications/config"
    )


def command_developer_apply(args: argparse.Namespace) -> Any:
    _require_yes(args, "Submitting a developer application")
    if not args.agreed:
        raise CliError("--agreed is required")
    return _make_client(args, require_cookie=False).post(
        "/developer-applications",
        json_body={
            "captcha": _captcha_payload(args),
            "name": args.name,
            "email": args.email,
            "code": args.code,
            "country": args.country,
            "description": args.description,
            "agreed": True,
        },
    )


def command_developer_activation_info(args: argparse.Namespace) -> Any:
    return _make_client(args, require_cookie=False).post(
        "/developer-activation/info", json_body={"token": args.token}
    )


def command_developer_activation_phone_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending an activation phone code")
    return _make_client(args, require_cookie=False).post(
        "/developer-activation/phone/verification-codes",
        json_body={
            "token": args.token,
            "phone": args.phone,
            "captcha": _captcha_payload(args),
        },
    )


def command_developer_activate(args: argparse.Namespace) -> Any:
    _require_yes(args, "Activating a developer account")
    if args.password != args.confirm_password:
        raise CliError("--password and --confirm-password do not match")
    return _make_client(args, require_cookie=False).post(
        "/developer-activation",
        json_body={
            "captcha": _captcha_payload(args),
            "token": args.token,
            "password": args.password,
            "confirm_password": args.confirm_password,
            "phone": args.phone or "",
            "code": args.code or "",
        },
    )


def command_auth_send_login_code(args: argparse.Namespace) -> Any:
    _require_yes(args, "Sending a sign-in verification code")
    body: Dict[str, Any] = {
        "email": args.email,
        "captcha": _captcha_payload(args),
    }
    if args.purpose:
        body["purpose"] = args.purpose
    return _make_client(args, require_cookie=False).post(
        "/auth/email/login/verification-codes", json_body=body
    )


def command_auth_login(args: argparse.Namespace) -> Any:
    _require_yes(args, "Signing in")
    return _make_client(args, require_cookie=False).post(
        "/auth/email/login",
        json_body={
            "email": args.email,
            "password": args.password,
            "captcha": _captcha_payload(args),
        },
    )


def command_auth_verify(args: argparse.Namespace) -> Any:
    _require_yes(args, "Verifying a sign-in code")
    return _make_client(args, require_cookie=False).post(
        "/auth/email/login/verify",
        json_body={
            "email": args.email,
            "code": args.code,
            "captcha": _captcha_payload(args),
        },
    )


def command_auth_logout(args: argparse.Namespace) -> Any:
    _require_yes(args, "Signing out")
    client = _make_client(args)
    data = client.post("/auth/logout")
    client._cookies.clear()
    return {"result": data}


def _add_upload_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fpk", required=True, help="Path to a signed .fpk file")
    parser.add_argument("--batch-id", help="Upload batch ID; generated when omitted")
    parser.add_argument("--concurrency", type=int, help="Chunk workers, 1-64")
    parser.add_argument(
        "--wait-timeout",
        type=float,
        default=1800.0,
        help="Seconds to wait for queueing or processing (default: 1800)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Upload status poll interval in seconds (default: 1)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=8,
        help="Retries per chunk for 429, 5xx, 15004, and network errors",
    )
    parser.add_argument(
        "--ignore-open-versions",
        action="store_true",
        help="Upload even if the app has submitted, reviewing, processing, or approved versions",
    )
    parser.add_argument("--yes", action="store_true", help="Confirm the remote mutation")


def _add_yes(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--yes", action="store_true", help="Confirm the remote mutation")


def _add_captcha_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--captcha-json",
        help="Human-verification result as JSON; use '{}' when no challenge is required",
    )
    group.add_argument("--captcha-file", help="File containing the captcha JSON")


def _add_bool_pair(
    parser: argparse.ArgumentParser,
    positive: str,
    negative: str,
    positive_help: str,
    negative_help: str,
) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(positive, action="store_true", help=positive_help)
    group.add_argument(negative, action="store_true", help=negative_help)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Automate the fnOS developer center without the console UI."
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("FNOS_DEV_BASE_URL", DEFAULT_BASE_URL),
        help="Console API base URL",
    )
    parser.add_argument(
        "--cookie-file",
        help="Netscape cookie jar or raw Cookie header file; default ~/.config/fnos-dev-center/cookie.txt",
    )
    parser.add_argument(
        "--save-cookie-file",
        help="Persist the resulting Cookie header to this 0600 file",
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="JSON request timeout")

    commands = parser.add_subparsers(dest="command", required=True)

    whoami = commands.add_parser("whoami", help="Verify the session with GET /me")
    whoami.set_defaults(func=command_whoami)

    list_apps = commands.add_parser("list-apps", help="List applications")
    list_apps.add_argument("--keyword")
    list_apps.add_argument("--status")
    list_apps.add_argument("--page-size", type=int, default=100)
    list_apps.add_argument("--limit", type=int)
    list_apps.set_defaults(func=command_list_apps)

    find_app = commands.add_parser("find-app", help="Find an app by exact package name")
    find_app.add_argument("--app-name", required=True)
    find_app.set_defaults(func=command_find_app)

    create_app = commands.add_parser("create-app", help="Create an application")
    create_app.add_argument("--name", required=True, help="Display name")
    create_app.add_argument("--app-name", required=True, type=_app_name, help="Package name")
    create_app.add_argument("--yes", action="store_true", help="Confirm the remote mutation")
    create_app.set_defaults(func=command_create_app)

    upload = commands.add_parser("upload", help="Upload an FPK to an existing application")
    upload.add_argument("--app-id", required=True)
    _add_upload_options(upload)
    upload.set_defaults(func=command_upload)

    resume = commands.add_parser("resume-upload", help="Resume an existing upload task")
    resume.add_argument("--upload-id", required=True)
    _add_upload_options(resume)
    resume.set_defaults(func=command_resume_upload)

    submit = commands.add_parser("submit", help="Submit draft or rejected versions for review")
    submit.add_argument("--app-id", required=True)
    submit.add_argument(
        "--version-id",
        required=True,
        action="append",
        help="Version ID to include; repeat for a multi-platform batch",
    )
    submit.add_argument("--review-note", required=True)
    submit.add_argument("--yes", action="store_true", help="Confirm the remote mutation")
    submit.set_defaults(func=command_submit)

    publish = commands.add_parser("publish", help="Publish an approved version")
    publish.add_argument("--app-id", required=True)
    publish.add_argument("--version-id", required=True)
    publish.add_argument("--yes", action="store_true", help="Confirm the remote mutation")
    publish.set_defaults(func=command_publish)

    api = commands.add_parser("api", help="Call an arbitrary console API path")
    api.add_argument("--method", required=True, type=str.upper)
    api.add_argument("--path", required=True)
    api.add_argument("--query", action="append", type=_parse_query)
    api.add_argument("--header", action="append", type=_parse_header)
    api.add_argument("--json")
    api.add_argument("--json-file")
    api.add_argument("--data-file")
    api.add_argument("--content-type")
    api.add_argument("--accept", default="application/json")
    api.add_argument("--output")
    api.add_argument(
        "--allow-empty-cookie",
        action="store_true",
        help="Allow auth/bootstrap calls without an existing Cookie",
    )
    _add_yes(api)
    api.set_defaults(func=command_api)

    apps = commands.add_parser("apps", help="Application resources")
    app_actions = apps.add_subparsers(dest="action", required=True)
    app_list = app_actions.add_parser("list", help="List applications")
    app_list.add_argument("--keyword")
    app_list.add_argument("--status")
    app_list.add_argument("--page", type=int)
    app_list.add_argument("--page-size", type=int, default=100)
    app_list.add_argument("--limit", type=int)
    app_list.set_defaults(func=command_apps_list)
    app_check = app_actions.add_parser("creation-check", help="Run creation preflight")
    app_check.set_defaults(func=command_apps_creation_check)
    app_get = app_actions.add_parser("get", help="Get an application")
    app_get.add_argument("--app-id", required=True)
    app_get.set_defaults(func=command_apps_get)
    app_create = app_actions.add_parser("create", help="Create an application")
    app_create.add_argument("--name", required=True)
    app_create.add_argument("--app-name", required=True, type=_app_name)
    _add_yes(app_create)
    app_create.set_defaults(func=command_create_app)
    app_delete = app_actions.add_parser("delete", help="Delete an application")
    app_delete.add_argument("--app-id", required=True)
    _add_yes(app_delete)
    app_delete.set_defaults(func=command_apps_delete)

    uploads = commands.add_parser("uploads", help="Chunked upload resources")
    upload_actions = uploads.add_subparsers(dest="action", required=True)
    upload_list = upload_actions.add_parser("list", help="List upload tasks for an app")
    upload_list.add_argument("--app-id", required=True)
    upload_list.set_defaults(func=command_uploads_list)
    upload_start = upload_actions.add_parser("start", help="Create an upload task")
    upload_start.add_argument("--app-id", required=True)
    upload_start.add_argument("--fpk", required=True)
    upload_start.add_argument("--batch-id")
    _add_yes(upload_start)
    upload_start.set_defaults(func=command_uploads_start)
    upload_status = upload_actions.add_parser("status", help="Get an upload task")
    upload_status.add_argument("--upload-id", required=True)
    upload_status.set_defaults(func=command_uploads_status)
    upload_chunk = upload_actions.add_parser("chunk", help="Upload one missing chunk")
    upload_chunk.add_argument("--upload-id", required=True)
    upload_chunk.add_argument("--fpk", required=True)
    upload_chunk.add_argument("--index", type=int, required=True)
    upload_chunk.add_argument("--max-retries", type=int, default=8)
    _add_yes(upload_chunk)
    upload_chunk.set_defaults(func=command_uploads_chunk)
    upload_complete = upload_actions.add_parser("complete", help="Complete an upload")
    upload_complete.add_argument("--upload-id", required=True)
    _add_yes(upload_complete)
    upload_complete.set_defaults(func=command_uploads_complete)
    upload_cancel = upload_actions.add_parser("cancel", help="Cancel an upload")
    upload_cancel.add_argument("--upload-id", required=True)
    _add_yes(upload_cancel)
    upload_cancel.set_defaults(func=command_uploads_cancel)

    versions = commands.add_parser("versions", help="Version and storefront resources")
    version_actions = versions.add_subparsers(dest="action", required=True)
    version_get = version_actions.add_parser("get", help="Get a version")
    version_get.add_argument("--app-id", required=True)
    version_get.add_argument("--version-id", required=True)
    version_get.set_defaults(func=command_versions_get)
    version_create = version_actions.add_parser(
        "create", help="Create version metadata through the legacy endpoint"
    )
    version_create.add_argument("--app-id", required=True)
    version_create.add_argument("--display-name", required=True)
    version_create.add_argument("--platform", required=True)
    version_create.add_argument("--version", required=True)
    version_create.add_argument("--package-file", required=True)
    version_create.add_argument("--package-size", required=True)
    version_create.add_argument("--min-os", required=True)
    version_create.add_argument("--description", required=True)
    version_create.add_argument("--highlight", action="append")
    version_create.add_argument("--change-log", action="append")
    _add_yes(version_create)
    version_create.set_defaults(func=command_versions_create)
    version_submit = version_actions.add_parser(
        "submit", help="Submit one or more versions for review"
    )
    version_submit.add_argument("--app-id", required=True)
    version_submit.add_argument("--version-id", action="append", required=True)
    version_submit.add_argument("--review-note", required=True)
    _add_yes(version_submit)
    version_submit.set_defaults(func=command_submit)
    version_publish = version_actions.add_parser(
        "publish", help="Publish an approved version"
    )
    version_publish.add_argument("--app-id", required=True)
    version_publish.add_argument("--version-id", required=True)
    _add_yes(version_publish)
    version_publish.set_defaults(func=command_publish)
    version_settings = version_actions.add_parser(
        "update-settings", help="Update beta, maintainer, poster, or review settings"
    )
    version_settings.add_argument("--app-id", required=True)
    version_settings.add_argument("--version-id", required=True)
    settings_group = version_settings.add_mutually_exclusive_group()
    settings_group.add_argument("--settings-json")
    settings_group.add_argument("--settings-file")
    _add_bool_pair(
        version_settings,
        "--is-beta",
        "--not-beta",
        "Mark the version as beta",
        "Mark the version as non-beta",
    )
    _add_bool_pair(
        version_settings,
        "--show-maintainer",
        "--hide-maintainer",
        "Show the maintainer",
        "Hide the maintainer",
    )
    _add_bool_pair(
        version_settings,
        "--poster-changes",
        "--no-poster-changes",
        "Mark posters as changed",
        "Clear the poster-changed flag",
    )
    poster_urls_group = version_settings.add_mutually_exclusive_group()
    poster_urls_group.add_argument("--poster-urls-json")
    poster_urls_group.add_argument("--poster-urls-file")
    version_settings.add_argument("--review-note")
    _add_yes(version_settings)
    version_settings.set_defaults(func=command_versions_update_settings)
    version_poster_upload = version_actions.add_parser(
        "upload-poster", help="Upload one JPEG or PNG screenshot"
    )
    version_poster_upload.add_argument("--app-id", required=True)
    version_poster_upload.add_argument("--version-id", required=True)
    version_poster_upload.add_argument("--poster-file", required=True)
    version_poster_upload.add_argument("--language", required=True)
    version_poster_upload.add_argument(
        "--size", required=True, choices=["large", "small", "medium"]
    )
    _add_yes(version_poster_upload)
    version_poster_upload.set_defaults(func=command_versions_upload_poster)
    version_posters = version_actions.add_parser(
        "save-posters", help="Save the complete poster URL map"
    )
    version_posters.add_argument("--app-id", required=True)
    version_posters.add_argument("--version-id", required=True)
    posters_group = version_posters.add_mutually_exclusive_group(required=True)
    posters_group.add_argument("--poster-urls-json")
    posters_group.add_argument("--poster-urls-file")
    _add_yes(version_posters)
    version_posters.set_defaults(func=command_versions_save_posters)
    version_revert = version_actions.add_parser(
        "revert-posters", help="Revert all poster changes"
    )
    version_revert.add_argument("--app-id", required=True)
    version_revert.add_argument("--version-id", required=True)
    _add_yes(version_revert)
    version_revert.set_defaults(func=command_versions_revert_posters)
    version_withdraw = version_actions.add_parser(
        "withdraw", help="Withdraw a submitted version"
    )
    version_withdraw.add_argument("--app-id", required=True)
    version_withdraw.add_argument("--version-id", required=True)
    _add_yes(version_withdraw)
    version_withdraw.set_defaults(func=command_versions_withdraw)
    version_unpublish = version_actions.add_parser(
        "unpublish", help="Unpublish an online version"
    )
    version_unpublish.add_argument("--app-id", required=True)
    version_unpublish.add_argument("--version-id", required=True)
    _add_yes(version_unpublish)
    version_unpublish.set_defaults(func=command_versions_unpublish)
    version_delete = version_actions.add_parser("delete", help="Delete a version")
    version_delete.add_argument("--app-id", required=True)
    version_delete.add_argument("--version-id", required=True)
    _add_yes(version_delete)
    version_delete.set_defaults(func=command_versions_delete)
    version_legacy_upload = version_actions.add_parser(
        "legacy-upload", help="Upload through POST /applications/versions/upload"
    )
    version_legacy_upload.add_argument("--fpk", required=True)
    version_legacy_upload.add_argument("--batch-id")
    _add_yes(version_legacy_upload)
    version_legacy_upload.set_defaults(func=command_versions_legacy_upload)

    history = commands.add_parser("history", help="Published version history")
    history_actions = history.add_subparsers(dest="action", required=True)
    history_list = history_actions.add_parser("list", help="List published history")
    history_list.add_argument("--app-id", required=True)
    history_list.set_defaults(func=command_history_list)
    history_code = history_actions.add_parser(
        "send-offline-code", help="Send an offline verification code"
    )
    history_code.add_argument("--app-id", required=True)
    history_code.add_argument("--version-id", action="append", required=True)
    _add_yes(history_code)
    history_code.set_defaults(func=command_history_send_offline_code)
    history_offline = history_actions.add_parser(
        "offline", help="Take one or more published versions offline"
    )
    history_offline.add_argument("--app-id", required=True)
    history_offline.add_argument("--version-id", action="append", required=True)
    history_offline.add_argument("--code", required=True)
    _add_yes(history_offline)
    history_offline.set_defaults(func=command_history_offline)

    reviews = commands.add_parser("reviews", help="Store reviews")
    review_actions = reviews.add_subparsers(dest="action", required=True)
    review_list = review_actions.add_parser("list", help="List store reviews")
    review_list.add_argument("--app-name", required=True)
    review_list.add_argument("--page", type=int, default=1)
    review_list.add_argument("--page-size", type=int, default=20)
    review_list.add_argument("--reply-filter", type=int, default=0)
    review_list.set_defaults(func=command_reviews_list)
    review_reply = review_actions.add_parser("reply", help="Reply to a review")
    review_reply.add_argument("--app-name", required=True)
    review_reply.add_argument("--review-id", required=True)
    review_reply.add_argument("--content", required=True)
    _add_yes(review_reply)
    review_reply.set_defaults(func=command_reviews_reply)
    review_feedback = review_actions.add_parser(
        "feedback", help="Save reviewer feedback"
    )
    review_feedback.add_argument("--app-name", required=True)
    review_feedback.add_argument("--review-id", required=True)
    review_feedback.add_argument("--type", dest="feedback_type", type=_json_scalar, required=True)
    _add_yes(review_feedback)
    review_feedback.set_defaults(func=command_reviews_feedback)

    review_queue = commands.add_parser("review-queue", help="Reviewer queue")
    queue_actions = review_queue.add_subparsers(dest="action", required=True)
    queue_list = queue_actions.add_parser("list", help="List versions awaiting review")
    queue_list.set_defaults(func=command_review_queue_list)
    queue_review = queue_actions.add_parser(
        "review", help="Approve or reject a version"
    )
    queue_review.add_argument("--app-id", required=True)
    queue_review.add_argument("--version-id", required=True)
    queue_review.add_argument("--decision", required=True, choices=["approve", "reject"])
    queue_review.add_argument("--review-note")
    _add_yes(queue_review)
    queue_review.set_defaults(func=command_review_queue_review)

    certificate = commands.add_parser("certificate", help="Developer certificate")
    certificate_actions = certificate.add_subparsers(dest="action", required=True)
    certificate_get = certificate_actions.add_parser("get", help="Get certificate state")
    certificate_get.set_defaults(func=command_certificate_get)
    certificate_events = certificate_actions.add_parser(
        "events", help="List certificate events"
    )
    certificate_events.set_defaults(func=command_certificate_events)
    certificate_issue = certificate_actions.add_parser(
        "issue", help="Issue or renew a certificate from a CSR"
    )
    certificate_issue.add_argument("--csr", required=True)
    _add_yes(certificate_issue)
    certificate_issue.set_defaults(func=command_certificate_issue)
    certificate_revoke = certificate_actions.add_parser(
        "revoke", help="Revoke the active certificate"
    )
    _add_yes(certificate_revoke)
    certificate_revoke.set_defaults(func=command_certificate_revoke)
    certificate_download = certificate_actions.add_parser(
        "download", help="Download the active certificate"
    )
    certificate_download.add_argument("--output", required=True)
    certificate_download.set_defaults(func=command_certificate_download)

    beta = commands.add_parser("beta", help="Test devices and beta apps")
    beta_actions = beta.add_subparsers(dest="action", required=True)
    beta_get = beta_actions.add_parser("get", help="Get beta group data")
    beta_get.set_defaults(func=command_beta_get)
    beta_add = beta_actions.add_parser("add-device", help="Add a test device")
    beta_add.add_argument("--device-sn", required=True)
    beta_add.add_argument("--remark")
    _add_yes(beta_add)
    beta_add.set_defaults(func=command_beta_add_device)
    beta_update = beta_actions.add_parser("update-device", help="Update a device remark")
    beta_update.add_argument("--device-id", required=True)
    beta_update.add_argument("--remark", required=True)
    _add_yes(beta_update)
    beta_update.set_defaults(func=command_beta_update_device)
    beta_delete = beta_actions.add_parser("delete-device", help="Remove a test device")
    beta_delete.add_argument("--device-id", required=True)
    _add_yes(beta_delete)
    beta_delete.set_defaults(func=command_beta_delete_device)
    beta_bind = beta_actions.add_parser("bind-app", help="Bind an app to beta devices")
    beta_bind.add_argument("--app-name", required=True)
    _add_yes(beta_bind)
    beta_bind.set_defaults(func=command_beta_bind_app)
    beta_unbind = beta_actions.add_parser(
        "unbind-app", help="Unbind an app from beta devices"
    )
    beta_unbind.add_argument("--app-name", required=True)
    _add_yes(beta_unbind)
    beta_unbind.set_defaults(func=command_beta_unbind_app)

    account = commands.add_parser("account", help="Developer account settings")
    account_actions = account.add_subparsers(dest="action", required=True)
    account_get = account_actions.add_parser("get", help="Get account settings")
    account_get.set_defaults(func=command_account_get)
    account_phone_code = account_actions.add_parser(
        "send-phone-code", help="Send an emergency-phone code"
    )
    account_phone_code.add_argument("--phone", required=True)
    _add_yes(account_phone_code)
    account_phone_code.set_defaults(func=command_account_send_phone_code)
    account_phone = account_actions.add_parser(
        "change-phone", help="Change the emergency phone"
    )
    account_phone.add_argument("--phone", required=True)
    account_phone.add_argument("--code", required=True)
    _add_yes(account_phone)
    account_phone.set_defaults(func=command_account_change_phone)
    account_email_code = account_actions.add_parser(
        "send-email-code", help="Send a new-email code"
    )
    account_email_code.add_argument("--email", required=True)
    _add_yes(account_email_code)
    account_email_code.set_defaults(func=command_account_send_email_code)
    account_email = account_actions.add_parser(
        "change-email", help="Change the sign-in email"
    )
    account_email.add_argument("--email", required=True)
    account_email.add_argument("--code", required=True)
    _add_yes(account_email)
    account_email.set_defaults(func=command_account_change_email)
    account_password_code = account_actions.add_parser(
        "send-password-code", help="Send a password-change code"
    )
    _add_yes(account_password_code)
    account_password_code.set_defaults(func=command_account_send_password_code)
    account_password = account_actions.add_parser(
        "change-password", help="Change the sign-in password"
    )
    account_password.add_argument("--code", required=True)
    account_password.add_argument("--password", required=True)
    account_password.add_argument("--confirm-password", required=True)
    _add_yes(account_password)
    account_password.set_defaults(func=command_account_change_password)

    auth = commands.add_parser("auth", help="Login, registration, and activation")
    auth_actions = auth.add_subparsers(dest="action", required=True)
    auth_config = auth_actions.add_parser(
        "config", help="Get human-verification configuration"
    )
    auth_config.set_defaults(func=command_auth_config)
    auth_register_code = auth_actions.add_parser(
        "send-register-code", help="Send a developer application code"
    )
    auth_register_code.add_argument("--email", required=True)
    _add_captcha_options(auth_register_code)
    _add_yes(auth_register_code)
    auth_register_code.set_defaults(func=command_auth_register_code)
    auth_login_code = auth_actions.add_parser(
        "send-login-code", help="Send a sign-in verification code"
    )
    auth_login_code.add_argument("--email", required=True)
    auth_login_code.add_argument("--purpose")
    _add_captcha_options(auth_login_code)
    _add_yes(auth_login_code)
    auth_login_code.set_defaults(func=command_auth_send_login_code)
    auth_login = auth_actions.add_parser("login", help="Sign in with email and password")
    auth_login.add_argument("--email", required=True)
    auth_login.add_argument("--password", required=True)
    _add_captcha_options(auth_login)
    _add_yes(auth_login)
    auth_login.set_defaults(func=command_auth_login)
    auth_verify = auth_actions.add_parser(
        "verify", help="Verify a new-device sign-in code"
    )
    auth_verify.add_argument("--email", required=True)
    auth_verify.add_argument("--code", required=True)
    _add_captcha_options(auth_verify)
    _add_yes(auth_verify)
    auth_verify.set_defaults(func=command_auth_verify)
    auth_logout = auth_actions.add_parser("logout", help="Sign out")
    _add_yes(auth_logout)
    auth_logout.set_defaults(func=command_auth_logout)

    developer = commands.add_parser(
        "developer", help="Developer application and activation"
    )
    developer_actions = developer.add_subparsers(dest="action", required=True)
    developer_config = developer_actions.add_parser(
        "config", help="Get developer application configuration"
    )
    developer_config.set_defaults(func=command_developer_config)
    developer_apply = developer_actions.add_parser(
        "apply", help="Apply for a developer account"
    )
    developer_apply.add_argument("--name", required=True)
    developer_apply.add_argument("--email", required=True)
    developer_apply.add_argument("--code", required=True)
    developer_apply.add_argument("--country", default="CN")
    developer_apply.add_argument("--description", required=True)
    developer_apply.add_argument("--agreed", action="store_true")
    _add_captcha_options(developer_apply)
    _add_yes(developer_apply)
    developer_apply.set_defaults(func=command_developer_apply)
    developer_info = developer_actions.add_parser(
        "activation-info", help="Inspect a developer activation token"
    )
    developer_info.add_argument("--token", required=True)
    developer_info.set_defaults(func=command_developer_activation_info)
    developer_phone = developer_actions.add_parser(
        "activation-phone-code", help="Send an activation phone code"
    )
    developer_phone.add_argument("--token", required=True)
    developer_phone.add_argument("--phone", required=True)
    _add_captcha_options(developer_phone)
    _add_yes(developer_phone)
    developer_phone.set_defaults(func=command_developer_activation_phone_code)
    developer_activate = developer_actions.add_parser(
        "activate", help="Activate a developer account"
    )
    developer_activate.add_argument("--token", required=True)
    developer_activate.add_argument("--password", required=True)
    developer_activate.add_argument("--confirm-password", required=True)
    developer_activate.add_argument("--phone")
    developer_activate.add_argument("--code")
    _add_captcha_options(developer_activate)
    _add_yes(developer_activate)
    developer_activate.set_defaults(func=command_developer_activate)

    return parser


def _error_payload(exc: Exception) -> Dict[str, Any]:
    error: Dict[str, Any] = {"message": str(exc)}
    if isinstance(exc, ApiError):
        if exc.code is not None:
            error["code"] = exc.code
        if exc.http_status is not None:
            error["http_status"] = exc.http_status
    return {"ok": False, "error": error}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "wait_timeout", 1.0) <= 0:
        parser.error("--wait-timeout must be greater than zero")
    if getattr(args, "poll_interval", 1.0) <= 0:
        parser.error("--poll-interval must be greater than zero")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if getattr(args, "method", None) not in (None, "GET", "POST", "PUT", "PATCH", "DELETE"):
        parser.error("--method must be GET, POST, PUT, PATCH, or DELETE")
    if getattr(args, "concurrency", None) is not None and not 1 <= args.concurrency <= 64:
        parser.error("--concurrency must be between 1 and 64")
    if getattr(args, "max_retries", 0) < 0:
        parser.error("--max-retries cannot be negative")
    if getattr(args, "page_size", 1) <= 0:
        parser.error("--page-size must be greater than zero")
    if getattr(args, "page", None) is not None and args.page <= 0:
        parser.error("--page must be greater than zero")
    if getattr(args, "limit", None) is not None and args.limit <= 0:
        parser.error("--limit must be greater than zero")
    if getattr(args, "index", 0) < 0:
        parser.error("--index cannot be negative")

    try:
        result = args.func(args)
    except (CliError, ApiError, OSError) as exc:
        print(json.dumps(_error_payload(exc), ensure_ascii=False), file=sys.stdout)
        return 1
    except KeyboardInterrupt:
        print(
            json.dumps(
                {"ok": False, "error": {"message": "Interrupted"}},
                ensure_ascii=False,
            ),
            file=sys.stdout,
        )
        return 130

    client = getattr(args, "_client", None)
    if client is not None and args.save_cookie_file:
        try:
            saved = save_cookie_header(args.save_cookie_file, client.cookie_header)
            log("Saved Cookie header to {}".format(saved))
        except OSError as exc:
            print(
                json.dumps(
                    _error_payload(
                        CliError("Unable to save cookies: {}".format(exc))
                    ),
                    ensure_ascii=False,
                ),
                file=sys.stdout,
            )
            return 1

    print(json.dumps({"ok": True, "data": result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
