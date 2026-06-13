from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class ArtifactName(StrEnum):
    LOGS = "logs"
    VIDEO = "video"
    NETWORK = "network"
    SCREENSHOTS = "screenshots"


class ArtifactStatus(StrEnum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


ALL_ARTIFACTS: tuple[ArtifactName, ...] = (
    ArtifactName.LOGS,
    ArtifactName.VIDEO,
    ArtifactName.NETWORK,
    ArtifactName.SCREENSHOTS,
)


@dataclass(frozen=True)
class DownloadTask:
    artifact: ArtifactName
    filename: str
    url: str
    use_auth: bool


@dataclass(frozen=True)
class ArtifactFile:
    path: str
    bytes_downloaded: int

    @classmethod
    def from_path(cls, path: Path, bytes_downloaded: int, root: Path) -> "ArtifactFile":
        return cls(path=path.relative_to(root).as_posix(), bytes_downloaded=bytes_downloaded)


@dataclass
class ArtifactResult:
    name: ArtifactName
    status: ArtifactStatus = ArtifactStatus.PENDING
    files: list[ArtifactFile] = field(default_factory=list)
    message: str = ""
    updated_at: str = ""

    @property
    def bytes_downloaded(self) -> int:
        return sum(file.bytes_downloaded for file in self.files)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name.value,
            "status": self.status.value,
            "files": [file.__dict__ for file in self.files],
            "bytes_downloaded": self.bytes_downloaded,
            "message": self.message,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArtifactResult":
        return cls(
            name=ArtifactName(data["name"]),
            status=ArtifactStatus(data["status"]),
            files=[ArtifactFile(**file) for file in data.get("files", [])],
            message=data.get("message", ""),
            updated_at=data.get("updated_at", ""),
        )

