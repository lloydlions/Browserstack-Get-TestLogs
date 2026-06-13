from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class ConfigError(ValueError):
    """Raised when configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    browserstack_id: str
    browserstack_key: str
    build_id: str
    session_id: str
    output_dir: Path = Path("output")
    request_timeout_seconds: float = 60
    download_retries: int = 2
    output_retention_days: int = 14
    base_url: str = "https://api.browserstack.com"


def load_settings(
    env_file: Path = Path(".env"),
    environ: Mapping[str, str] | None = None,
    *,
    require_build_session: bool = True,
    build_id_override: str | None = None,
    session_id_override: str | None = None,
    output_dir_override: Path | None = None,
    base_url_override: str | None = None,
) -> Settings:
    values = _read_env_file(env_file)
    values.update(dict(environ if environ is not None else os.environ))

    browserstack_id = _required(values, "BROWSERSTACK_ID")
    browserstack_key = _required(values, "BROWSERSTACK_KEY")
    build_id = build_id_override or values.get("BUILD_ID", "").strip()
    session_id = session_id_override or values.get("SESSION_ID", "").strip()

    if require_build_session:
        if not build_id:
            raise ConfigError("Missing required environment value: BUILD_ID")
        if not session_id:
            raise ConfigError("Missing required environment value: SESSION_ID")

    output_dir = output_dir_override or Path(values.get("OUTPUT_DIR", "output"))
    request_timeout = _as_float(values.get("REQUEST_TIMEOUT_SECONDS", "60"), "REQUEST_TIMEOUT_SECONDS")
    retries = _as_int(values.get("DOWNLOAD_RETRIES", "2"), "DOWNLOAD_RETRIES")
    retention_days = _as_int(values.get("OUTPUT_RETENTION_DAYS", "14"), "OUTPUT_RETENTION_DAYS")

    if retries < 0:
        raise ConfigError("DOWNLOAD_RETRIES must be zero or greater")
    if retention_days < 0:
        raise ConfigError("OUTPUT_RETENTION_DAYS must be zero or greater")

    return Settings(
        browserstack_id=browserstack_id,
        browserstack_key=browserstack_key,
        build_id=build_id,
        session_id=session_id,
        output_dir=output_dir,
        request_timeout_seconds=request_timeout,
        download_retries=retries,
        output_retention_days=retention_days,
        base_url=(base_url_override or values.get("BROWSERSTACK_BASE_URL") or "https://api.browserstack.com").rstrip("/"),
    )


def _required(values: Mapping[str, str], key: str) -> str:
    value = values.get(key, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment value: {key}")
    return value


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"Invalid .env line {line_number}: expected KEY=VALUE")

        key, raw_value = line.split("=", 1)
        key = key.strip()
        value = raw_value.strip()
        if not key:
            raise ConfigError(f"Invalid .env line {line_number}: key is empty")

        values[key] = _unquote(value)
    return values


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _as_int(value: str, key: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"{key} must be an integer") from exc


def _as_float(value: str, key: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ConfigError(f"{key} must be a number") from exc
    if parsed <= 0:
        raise ConfigError(f"{key} must be greater than zero")
    return parsed
