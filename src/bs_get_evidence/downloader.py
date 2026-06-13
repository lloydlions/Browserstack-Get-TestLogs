from __future__ import annotations

from pathlib import Path
from typing import Protocol

from bs_get_evidence.artifacts import (
    ALL_ARTIFACTS,
    ArtifactFile,
    ArtifactName,
    ArtifactResult,
    ArtifactStatus,
    DownloadTask,
)
from bs_get_evidence.browserstack_client import BrowserStackClient, BrowserStackError
from bs_get_evidence.manifest import Manifest
from bs_get_evidence.paths import create_output_run_dir, find_latest_output_run


class Reporter(Protocol):
    def artifact_started(self, artifact: ArtifactName, destination: Path) -> None: ...

    def artifact_progress(
        self,
        artifact: ArtifactName,
        downloaded: int,
        total: int | None,
    ) -> None: ...

    def artifact_finished(self, result: ArtifactResult) -> None: ...


class NullReporter:
    def artifact_started(self, artifact: ArtifactName, destination: Path) -> None:
        return None

    def artifact_progress(
        self,
        artifact: ArtifactName,
        downloaded: int,
        total: int | None,
    ) -> None:
        return None

    def artifact_finished(self, result: ArtifactResult) -> None:
        return None


class EvidenceDownloader:
    def __init__(
        self,
        client: BrowserStackClient,
        *,
        output_root: Path,
        reporter: Reporter | None = None,
    ) -> None:
        self.client = client
        self.output_root = output_root
        self.reporter = reporter or NullReporter()

    def download(
        self,
        *,
        build_id: str,
        session_id: str,
        selected_artifacts: set[ArtifactName],
        overwrite: bool,
        retry_failed: bool,
    ) -> Manifest:
        if retry_failed:
            output_dir = find_latest_output_run(self.output_root)
            manifest = Manifest.load(output_dir)
            build_id = manifest.build_id
            session_id = manifest.session_id
            selected_artifacts = selected_artifacts & manifest.failed_artifacts()
        else:
            output_dir = create_output_run_dir(self.output_root, build_id)
            manifest = Manifest.new(build_id=build_id, session_id=session_id, output_dir=output_dir)
            manifest.save()

        if not selected_artifacts:
            manifest.save()
            return manifest

        session_details = self.client.get_session_details(session_id)

        if not retry_failed:
            self._mark_not_requested(manifest, selected_artifacts)

        for artifact in ALL_ARTIFACTS:
            if artifact not in selected_artifacts:
                continue
            result = self._download_artifact(
                artifact=artifact,
                session_id=session_id,
                session_details=session_details,
                output_dir=manifest.output_dir,
                overwrite=overwrite,
                retry_failed=retry_failed,
            )
            manifest.mark(result)
            manifest.save()

        return manifest

    def _mark_not_requested(
        self,
        manifest: Manifest,
        selected_artifacts: set[ArtifactName],
    ) -> None:
        for artifact in ALL_ARTIFACTS:
            if artifact not in selected_artifacts:
                manifest.mark(
                    ArtifactResult(
                        name=artifact,
                        status=ArtifactStatus.SKIPPED,
                        message="Not requested.",
                    )
                )

    def _download_artifact(
        self,
        *,
        artifact: ArtifactName,
        session_id: str,
        session_details: dict,
        output_dir: Path,
        overwrite: bool,
        retry_failed: bool,
    ) -> ArtifactResult:
        tasks = resolve_download_tasks(artifact, session_id, session_details)
        if not tasks:
            status = ArtifactStatus.FAILED if artifact == ArtifactName.VIDEO else ArtifactStatus.SKIPPED
            return ArtifactResult(
                name=artifact,
                status=status,
                message=_missing_artifact_message(artifact),
            )

        files: list[ArtifactFile] = []
        skipped_existing: list[str] = []
        try:
            for task in tasks:
                destination = output_dir / task.filename
                if destination.exists() and not overwrite:
                    skipped_existing.append(task.filename)
                    continue

                self.reporter.artifact_started(artifact, destination)
                stats = self.client.download(
                    task.url,
                    destination,
                    use_auth=task.use_auth,
                    progress=lambda downloaded, total, name=artifact: self.reporter.artifact_progress(
                        name,
                        downloaded,
                        total,
                    ),
                )
                files.append(
                    ArtifactFile.from_path(
                        destination,
                        stats.bytes_downloaded,
                        output_dir,
                    )
                )

            if files:
                message = ""
                if skipped_existing:
                    message = f"Skipped existing files: {', '.join(skipped_existing)}."
                result = ArtifactResult(
                    name=artifact,
                    status=ArtifactStatus.SUCCESS,
                    files=files,
                    message=message,
                )
                self.reporter.artifact_finished(result)
                return result

            status = ArtifactStatus.FAILED if retry_failed and skipped_existing else ArtifactStatus.SKIPPED
            message = "All target files already exist. Pass --overwrite to replace them."
            if status == ArtifactStatus.FAILED:
                message = "Target files already exist. Pass --overwrite to retry and replace them."
            result = ArtifactResult(
                name=artifact,
                status=status,
                message=message,
            )
            self.reporter.artifact_finished(result)
            return result
        except BrowserStackError as exc:
            result = ArtifactResult(
                name=artifact,
                status=ArtifactStatus.FAILED,
                files=files,
                message=str(exc),
            )
            self.reporter.artifact_finished(result)
            return result


def resolve_download_tasks(
    artifact: ArtifactName,
    session_id: str,
    session_details: dict,
) -> list[DownloadTask]:
    if artifact == ArtifactName.LOGS:
        return [
            DownloadTask(
                artifact=artifact,
                filename="logs.txt",
                url=f"/automate/sessions/{session_id}/logs",
                use_auth=True,
            ),
            DownloadTask(
                artifact=artifact,
                filename="consolelogs.json",
                url=f"/automate/sessions/{session_id}/consolelogs",
                use_auth=True,
            ),
        ]

    if artifact == ArtifactName.NETWORK:
        return [
            DownloadTask(
                artifact=artifact,
                filename="network.har",
                url=f"/automate/sessions/{session_id}/networklogs",
                use_auth=True,
            )
        ]

    if artifact == ArtifactName.VIDEO:
        video_url = _first_string(session_details.get("video_url"))
        if not video_url:
            return [
                DownloadTask(
                    artifact=artifact,
                    filename="video.mp4",
                    url=f"/automate/sessions/{session_id}/video",
                    use_auth=True,
                )
            ]
        return [
            DownloadTask(
                artifact=artifact,
                filename="video.mp4",
                url=video_url,
                use_auth=False,
            )
        ]

    if artifact == ArtifactName.SCREENSHOTS:
        urls = _extract_screenshot_urls(session_details)
        return [
            DownloadTask(
                artifact=artifact,
                filename=f"screenshot-{index:03d}.png",
                url=url,
                use_auth=False,
            )
            for index, url in enumerate(urls, start=1)
        ]

    return []


def _missing_artifact_message(artifact: ArtifactName) -> str:
    if artifact == ArtifactName.VIDEO:
        return "No video download source was found. The session may still be processing or video may be disabled."
    if artifact == ArtifactName.SCREENSHOTS:
        return "Disabled."
    return "No downloadable source was found for this artifact."


def _extract_screenshot_urls(session_details: dict) -> list[str]:
    candidate_keys = (
        "screenshot_url",
        "screenshots_url",
        "visual_logs_url",
        "visual_log_url",
        "screenshots",
        "visual_logs",
    )
    urls: list[str] = []
    for key in candidate_keys:
        urls.extend(_extract_urls(session_details.get(key)))
    return _dedupe(urls)


def _extract_urls(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if value.startswith(("http://", "https://", "/")) else []
    if isinstance(value, dict):
        urls: list[str] = []
        for key in ("url", "screenshot_url", "image_url", "download_url"):
            urls.extend(_extract_urls(value.get(key)))
        return urls
    if isinstance(value, list):
        urls = []
        for item in value:
            urls.extend(_extract_urls(item))
        return urls
    return []


def _first_string(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped
