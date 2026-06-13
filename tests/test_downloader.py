from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from bs_get_evidence.artifacts import ArtifactName, ArtifactStatus
from bs_get_evidence.browserstack_client import DownloadStats
from bs_get_evidence.downloader import EvidenceDownloader, resolve_download_tasks


@dataclass
class FakeClient:
    session_details: dict
    failures: set[str] | None = None

    def __post_init__(self) -> None:
        self.downloaded: list[str] = []
        if self.failures is None:
            self.failures = set()

    def get_session_details(self, session_id: str) -> dict:
        return self.session_details

    def download(self, url: str, destination: Path, *, use_auth: bool, progress=None) -> DownloadStats:
        if destination.name in self.failures:
            from bs_get_evidence.browserstack_client import BrowserStackError

            raise BrowserStackError("planned failure")
        destination.write_bytes(b"evidence")
        self.downloaded.append(destination.name)
        if progress is not None:
            progress(8, 8)
        return DownloadStats(bytes_downloaded=8)


class DownloaderTests(unittest.TestCase):
    def test_resolves_core_artifacts(self) -> None:
        session = {"video_url": "https://example.com/video.mp4"}

        logs = resolve_download_tasks(ArtifactName.LOGS, "abc", session)
        video = resolve_download_tasks(ArtifactName.VIDEO, "abc", session)
        network = resolve_download_tasks(ArtifactName.NETWORK, "abc", session)

        self.assertEqual(logs[0].filename, "logs.txt")
        self.assertEqual(logs[1].filename, "consolelogs.json")
        self.assertEqual(video[0].filename, "video.mp4")
        self.assertEqual(network[0].filename, "network.har")

    def test_download_all_selected_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient({"video_url": "https://example.com/video.mp4"})
            downloader = EvidenceDownloader(client, output_root=Path(tmp))

            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.LOGS, ArtifactName.VIDEO, ArtifactName.NETWORK},
                overwrite=False,
                retry_failed=False,
            )

            self.assertEqual(manifest.artifacts[ArtifactName.LOGS].status, ArtifactStatus.SUCCESS)
            self.assertEqual(manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.SUCCESS)
            self.assertEqual(manifest.artifacts[ArtifactName.NETWORK].status, ArtifactStatus.SUCCESS)
            self.assertEqual(manifest.artifacts[ArtifactName.SCREENSHOTS].status, ArtifactStatus.SKIPPED)
            self.assertEqual(set(client.downloaded), {"logs.txt", "consolelogs.json", "video.mp4", "network.har"})

    def test_skips_existing_file_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp)
            client = FakeClient({"video_url": "https://example.com/video.mp4"})
            downloader = EvidenceDownloader(client, output_root=output_root)

            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=False,
                retry_failed=False,
            )
            video_path = next(output_root.iterdir()) / "video.mp4"
            video_path.write_bytes(b"existing")

            retry_manifest = downloader.download(
                build_id=manifest.build_id,
                session_id=manifest.session_id,
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=False,
                retry_failed=True,
            )

            self.assertEqual(retry_manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.SUCCESS)
            self.assertEqual(video_path.read_bytes(), b"existing")

    def test_retry_failed_uses_latest_manifest_and_failed_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp)
            failing_client = FakeClient(
                {"video_url": "https://example.com/video.mp4"},
                failures={"video.mp4"},
            )
            downloader = EvidenceDownloader(failing_client, output_root=output_root)
            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=True,
                retry_failed=False,
            )
            self.assertEqual(manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.FAILED)

            passing_client = FakeClient({"video_url": "https://example.com/video.mp4"})
            retry_downloader = EvidenceDownloader(passing_client, output_root=output_root)
            retry_manifest = retry_downloader.download(
                build_id="ignored",
                session_id="ignored",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=True,
                retry_failed=True,
            )

            self.assertEqual(retry_manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.SUCCESS)
            self.assertEqual(passing_client.downloaded, ["video.mp4"])

    def test_missing_video_url_uses_authenticated_video_endpoint_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient({})
            downloader = EvidenceDownloader(client, output_root=Path(tmp))

            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=False,
                retry_failed=False,
            )

            self.assertEqual(manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.SUCCESS)
            self.assertEqual(client.downloaded, ["video.mp4"])

    def test_missing_screenshots_are_reported_as_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient({})
            downloader = EvidenceDownloader(client, output_root=Path(tmp))

            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.SCREENSHOTS},
                overwrite=False,
                retry_failed=False,
            )

            self.assertEqual(manifest.artifacts[ArtifactName.SCREENSHOTS].status, ArtifactStatus.SKIPPED)
            self.assertEqual(manifest.artifacts[ArtifactName.SCREENSHOTS].message, "Disabled.")

    def test_retry_failed_without_overwrite_keeps_existing_file_retryable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp)
            failing_client = FakeClient(
                {"video_url": "https://example.com/video.mp4"},
                failures={"video.mp4"},
            )
            downloader = EvidenceDownloader(failing_client, output_root=output_root)
            manifest = downloader.download(
                build_id="build",
                session_id="session",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=True,
                retry_failed=False,
            )
            output_dir = manifest.output_dir
            (output_dir / "video.mp4").write_bytes(b"existing")

            passing_client = FakeClient({"video_url": "https://example.com/video.mp4"})
            retry_downloader = EvidenceDownloader(passing_client, output_root=output_root)
            retry_manifest = retry_downloader.download(
                build_id="ignored",
                session_id="ignored",
                selected_artifacts={ArtifactName.VIDEO},
                overwrite=False,
                retry_failed=True,
            )

            self.assertEqual(retry_manifest.artifacts[ArtifactName.VIDEO].status, ArtifactStatus.FAILED)
            self.assertEqual(passing_client.downloaded, [])


if __name__ == "__main__":
    unittest.main()
