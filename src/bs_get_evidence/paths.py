from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path


MANIFEST_FILENAME = "manifest.json"


def create_output_run_dir(output_root: Path, build_id: str, now: datetime | None = None) -> Path:
    timestamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    run_dir = output_root / f"{timestamp}-{sanitize_path_part(build_id)}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def find_latest_output_run(output_root: Path) -> Path:
    if not output_root.exists():
        raise FileNotFoundError(f"No output directory found at {output_root}")

    candidates = [
        path
        for path in output_root.iterdir()
        if path.is_dir() and (path / MANIFEST_FILENAME).is_file()
    ]
    if not candidates:
        raise FileNotFoundError(f"No previous download manifests found under {output_root}")

    return max(candidates, key=lambda path: (path.stat().st_mtime, path.name))


def cleanup_expired_output_runs(
    output_root: Path,
    *,
    retention_days: int,
    now: datetime | None = None,
) -> list[Path]:
    if retention_days <= 0 or not output_root.exists():
        return []

    current_time = (now or datetime.now()).timestamp()
    max_age_seconds = retention_days * 24 * 60 * 60
    deleted: list[Path] = []

    for path in output_root.iterdir():
        if not path.is_dir() or not _is_managed_output_dir(path):
            continue
        age_seconds = current_time - path.stat().st_mtime
        if age_seconds <= max_age_seconds:
            continue
        shutil.rmtree(path)
        deleted.append(path)

    return deleted


def sanitize_path_part(value: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    sanitized = sanitized.strip("._-")
    return sanitized or "unknown"


def _is_managed_output_dir(path: Path) -> bool:
    return (path / MANIFEST_FILENAME).is_file() or not any(path.iterdir())
