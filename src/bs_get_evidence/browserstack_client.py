from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


class BrowserStackError(RuntimeError):
    """Raised when a BrowserStack API request fails."""


@dataclass(frozen=True)
class DownloadStats:
    bytes_downloaded: int


ProgressCallback = Callable[[int, int | None], None]


class BrowserStackClient:
    def __init__(
        self,
        username: str,
        access_key: str,
        *,
        base_url: str = "https://api.browserstack.com",
        timeout_seconds: float = 60,
        retries: int = 2,
    ) -> None:
        self.username = username
        self.access_key = access_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.retries = retries

    def get_session_details(self, session_id: str) -> dict:
        response = self._request_bytes(f"/automate/sessions/{session_id}.json", use_auth=True)
        try:
            data = json.loads(response.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise BrowserStackError("BrowserStack returned invalid session JSON") from exc

        session = data.get("automation_session")
        if not isinstance(session, dict):
            raise BrowserStackError("BrowserStack session response did not contain automation_session")
        return session

    def download(
        self,
        url: str,
        destination: Path,
        *,
        use_auth: bool,
        progress: ProgressCallback | None = None,
    ) -> DownloadStats:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_destination = destination.with_name(f"{destination.name}.part")

        try:
            bytes_downloaded = self._download_to_file(
                url,
                temp_destination,
                use_auth=use_auth,
                progress=progress,
            )
            temp_destination.replace(destination)
            return DownloadStats(bytes_downloaded=bytes_downloaded)
        except Exception:
            if temp_destination.exists():
                temp_destination.unlink()
            raise

    def _download_to_file(
        self,
        url: str,
        destination: Path,
        *,
        use_auth: bool,
        progress: ProgressCallback | None,
    ) -> int:
        absolute_url = self._absolute_url(url)
        attempt = 0
        while True:
            try:
                request = self._request(absolute_url, use_auth=use_auth)
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    total = _content_length(response.headers.get("Content-Length"))
                    downloaded = 0
                    with destination.open("wb") as file:
                        while True:
                            chunk = response.read(1024 * 256)
                            if not chunk:
                                break
                            file.write(chunk)
                            downloaded += len(chunk)
                            if progress is not None:
                                progress(downloaded, total)
                    return downloaded
            except (HTTPError, URLError, TimeoutError) as exc:
                if not self._should_retry(exc, attempt):
                    raise BrowserStackError(_format_download_error(absolute_url, exc)) from exc
                attempt += 1
                time.sleep(min(2**attempt, 8))

    def _request_bytes(self, url: str, *, use_auth: bool) -> bytes:
        absolute_url = self._absolute_url(url)
        attempt = 0
        while True:
            try:
                request = self._request(absolute_url, use_auth=use_auth)
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    return response.read()
            except (HTTPError, URLError, TimeoutError) as exc:
                if not self._should_retry(exc, attempt):
                    raise BrowserStackError(_format_download_error(absolute_url, exc)) from exc
                attempt += 1
                time.sleep(min(2**attempt, 8))

    def _request(self, absolute_url: str, *, use_auth: bool) -> Request:
        headers = {"User-Agent": "bs-get-evidence/0.1"}
        if use_auth:
            headers["Authorization"] = f"Basic {self._auth_token()}"
        return Request(absolute_url, headers=headers)

    def _auth_token(self) -> str:
        token = f"{self.username}:{self.access_key}".encode("utf-8")
        return base64.b64encode(token).decode("ascii")

    def _absolute_url(self, url: str) -> str:
        parsed = urlparse(url)
        if parsed.scheme and parsed.netloc:
            return url
        if not url.startswith("/"):
            url = f"/{url}"
        return f"{self.base_url}{url}"

    def _should_retry(self, exc: HTTPError | URLError | TimeoutError, attempt: int) -> bool:
        if attempt >= self.retries:
            return False
        if isinstance(exc, HTTPError):
            return exc.code == 429 or 500 <= exc.code <= 599
        return True


def _content_length(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _format_download_error(url: str, exc: HTTPError | URLError | TimeoutError) -> str:
    if isinstance(exc, HTTPError):
        return f"Request failed for {url}: HTTP {exc.code} {exc.reason}"
    if isinstance(exc, URLError):
        return f"Request failed for {url}: {exc.reason}"
    return f"Request timed out for {url}"

