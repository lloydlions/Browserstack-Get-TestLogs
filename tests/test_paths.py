from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from bs_get_evidence.manifest import Manifest
from bs_get_evidence.paths import (
    cleanup_expired_output_runs,
    create_output_run_dir,
    find_latest_output_run,
    sanitize_path_part,
)


class PathTests(unittest.TestCase):
    def test_create_output_run_dir_uses_timestamp_and_sanitized_build_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "output"
            run_dir = create_output_run_dir(
                output_root,
                "build/id:123",
                now=datetime(2026, 6, 10, 14, 30, 5),
            )

            self.assertEqual(run_dir.name, "20260610-143005-build_id_123")
            self.assertTrue(run_dir.is_dir())

    def test_find_latest_output_run_uses_manifest_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "output"
            first = output_root / "20260610-120000-build"
            second = output_root / "20260610-130000-build"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            Manifest.new("build", "session", first).save()
            Manifest.new("build", "session", second).save()

            latest = find_latest_output_run(output_root)

            self.assertEqual(latest, second)

    def test_sanitize_path_part_falls_back_for_empty_value(self) -> None:
        self.assertEqual(sanitize_path_part(" ::: "), "unknown")

    def test_cleanup_expired_output_runs_deletes_old_managed_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "output"
            old_run = output_root / "old"
            current_run = output_root / "current"
            unmanaged = output_root / "unmanaged"
            old_run.mkdir(parents=True)
            current_run.mkdir()
            unmanaged.mkdir()
            Manifest.new("build", "session", old_run).save()
            Manifest.new("build", "session", current_run).save()
            (unmanaged / "note.txt").write_text("keep", encoding="utf-8")

            old_timestamp = datetime(2026, 5, 1, 12, 0, 0).timestamp()
            current_timestamp = datetime(2026, 6, 9, 12, 0, 0).timestamp()
            os.utime(old_run, (old_timestamp, old_timestamp))
            os.utime(current_run, (current_timestamp, current_timestamp))
            os.utime(unmanaged, (old_timestamp, old_timestamp))

            deleted = cleanup_expired_output_runs(
                output_root,
                retention_days=14,
                now=datetime(2026, 6, 10, 12, 0, 0),
            )

            self.assertEqual(deleted, [old_run])
            self.assertFalse(old_run.exists())
            self.assertTrue(current_run.exists())
            self.assertTrue(unmanaged.exists())

    def test_cleanup_expired_output_runs_deletes_old_empty_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "output"
            empty_run = output_root / "empty"
            empty_run.mkdir(parents=True)
            old_timestamp = datetime(2026, 5, 1, 12, 0, 0).timestamp()
            os.utime(empty_run, (old_timestamp, old_timestamp))

            deleted = cleanup_expired_output_runs(
                output_root,
                retention_days=14,
                now=datetime(2026, 6, 10, 12, 0, 0),
            )

            self.assertEqual(deleted, [empty_run])
            self.assertFalse(empty_run.exists())


if __name__ == "__main__":
    unittest.main()
