from __future__ import annotations

import argparse
import sys
from pathlib import Path

from bs_get_evidence.artifacts import ALL_ARTIFACTS, ArtifactName, ArtifactResult
from bs_get_evidence.browserstack_client import BrowserStackClient, BrowserStackError
from bs_get_evidence.config import ConfigError, load_settings
from bs_get_evidence.downloader import EvidenceDownloader
from bs_get_evidence.manifest import Manifest
from bs_get_evidence.paths import cleanup_expired_output_runs, find_latest_output_run


class ConsoleReporter:
    def __init__(self) -> None:
        self._last_rendered: dict[ArtifactName, int] = {}

    def artifact_started(self, artifact: ArtifactName, destination: Path) -> None:
        print(f"[{artifact.value}] downloading -> {destination}")

    def artifact_progress(
        self,
        artifact: ArtifactName,
        downloaded: int,
        total: int | None,
    ) -> None:
        previous = self._last_rendered.get(artifact, 0)
        if downloaded - previous < 1024 * 1024 and downloaded != total:
            return
        self._last_rendered[artifact] = downloaded
        if total:
            print(f"[{artifact.value}] progress {format_bytes(downloaded)} / {format_bytes(total)}")
        else:
            print(f"[{artifact.value}] progress {format_bytes(downloaded)}")

    def artifact_finished(self, result: ArtifactResult) -> None:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command != "download":
        parser.print_help()
        return 2

    try:
        return run_download(args)
    except (ConfigError, BrowserStackError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bs-get-evidence")
    subparsers = parser.add_subparsers(dest="command")

    download = subparsers.add_parser("download", help="Download BrowserStack evidence")
    download.add_argument(
        "--only",
        action="append",
        default=[],
        help=(
            "Download only selected artifact types. "
            "Can be repeated or comma-separated. Choices: logs, video, network, screenshots."
        ),
    )
    download.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry failed artifacts from the latest output folder.",
    )
    download.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing artifact files instead of skipping them.",
    )
    download.add_argument(
        "--env-file",
        default=".env",
        help="Path to the .env file.",
    )
    download.add_argument(
        "--output-dir",
        default=None,
        help="Output directory. Defaults to OUTPUT_DIR from .env or output.",
    )
    download.add_argument(
        "--base-url",
        default=None,
        help="Override BrowserStack API base URL. Mostly useful for tests.",
    )
    return parser


def run_download(args: argparse.Namespace) -> int:
    selected_artifacts = parse_artifact_filter(args.only)
    env_file = Path(args.env_file)
    output_override = Path(args.output_dir) if args.output_dir else None

    if args.retry_failed:
        base_settings = load_settings(
            env_file,
            require_build_session=False,
            output_dir_override=output_override,
            base_url_override=args.base_url,
        )
        latest_output = find_latest_output_run(base_settings.output_dir)
        manifest = Manifest.load(latest_output)
        settings = load_settings(
            env_file,
            require_build_session=False,
            build_id_override=manifest.build_id,
            session_id_override=manifest.session_id,
            output_dir_override=base_settings.output_dir,
            base_url_override=args.base_url,
        )
        failed_artifacts = manifest.failed_artifacts()
        selected_artifacts = selected_artifacts & failed_artifacts
        if not selected_artifacts:
            print(f"No failed artifacts to retry in {latest_output}.")
            print_summary(manifest)
            return 0
    else:
        settings = load_settings(
            env_file,
            output_dir_override=output_override,
            base_url_override=args.base_url,
        )

    deleted_runs = cleanup_expired_output_runs(
        settings.output_dir,
        retention_days=settings.output_retention_days,
    )
    if deleted_runs:
        print(f"Retention cleanup deleted {len(deleted_runs)} old output folder(s).")

    client = BrowserStackClient(
        settings.browserstack_id,
        settings.browserstack_key,
        base_url=settings.base_url,
        timeout_seconds=settings.request_timeout_seconds,
        retries=settings.download_retries,
    )
    downloader = EvidenceDownloader(
        client,
        output_root=settings.output_dir,
        reporter=ConsoleReporter(),
    )
    final_manifest = downloader.download(
        build_id=settings.build_id,
        session_id=settings.session_id,
        selected_artifacts=selected_artifacts,
        overwrite=args.overwrite,
        retry_failed=args.retry_failed,
    )
    print_summary(final_manifest)
    return 1 if any_failed(final_manifest, selected_artifacts) else 0


def parse_artifact_filter(values: list[str]) -> set[ArtifactName]:
    if not values:
        return set(ALL_ARTIFACTS)

    selected: set[ArtifactName] = set()
    valid = {artifact.value: artifact for artifact in ALL_ARTIFACTS}
    for raw_value in values:
        for part in raw_value.split(","):
            value = part.strip().lower()
            if not value:
                continue
            if value == "all":
                selected.update(ALL_ARTIFACTS)
                continue
            if value not in valid:
                choices = ", ".join(valid)
                raise ValueError(f"Unknown artifact '{value}'. Choices: {choices}")
            selected.add(valid[value])
    return selected


def print_summary(manifest: Manifest) -> None:
    print("")
    print(f"Output: {manifest.output_dir}")
    print("Final status:")
    print(f"{'artifact':<14} {'status':<10} details")
    print(f"{'-' * 14} {'-' * 10} {'-' * 40}")
    for artifact in ALL_ARTIFACTS:
        result = manifest.artifacts[artifact]
        details = result.message
        if result.files:
            details = ", ".join(file.path for file in result.files)
            if result.message:
                details = f"{details} ({result.message})"
        print(f"{artifact.value:<14} {result.status.value:<10} {details}")


def any_failed(manifest: Manifest, selected_artifacts: set[ArtifactName]) -> bool:
    return any(
        manifest.artifacts[artifact].status.value == "failed"
        for artifact in selected_artifacts
        if artifact in manifest.artifacts
    )


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


if __name__ == "__main__":
    raise SystemExit(main())
