from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bs_get_evidence.artifacts import ALL_ARTIFACTS, ArtifactName, ArtifactResult, ArtifactStatus
from bs_get_evidence.paths import MANIFEST_FILENAME


SCHEMA_VERSION = 1


@dataclass
class Manifest:
    build_id: str
    session_id: str
    output_dir: Path
    created_at: str
    updated_at: str
    artifacts: dict[ArtifactName, ArtifactResult] = field(default_factory=dict)

    @classmethod
    def new(cls, build_id: str, session_id: str, output_dir: Path) -> "Manifest":
        now = utc_now()
        return cls(
            build_id=build_id,
            session_id=session_id,
            output_dir=output_dir,
            created_at=now,
            updated_at=now,
            artifacts={
                artifact: ArtifactResult(name=artifact, status=ArtifactStatus.PENDING, updated_at=now)
                for artifact in ALL_ARTIFACTS
            },
        )

    @classmethod
    def load(cls, output_dir: Path) -> "Manifest":
        path = output_dir / MANIFEST_FILENAME
        data = json.loads(path.read_text(encoding="utf-8"))
        artifacts = {
            ArtifactName(name): ArtifactResult.from_dict(result)
            for name, result in data.get("artifacts", {}).items()
        }
        return cls(
            build_id=data["build_id"],
            session_id=data["session_id"],
            output_dir=output_dir,
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            artifacts=artifacts,
        )

    def save(self) -> None:
        self.updated_at = utc_now()
        path = self.output_dir / MANIFEST_FILENAME
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")

    def mark(self, result: ArtifactResult) -> None:
        result.updated_at = utc_now()
        self.artifacts[result.name] = result

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "build_id": self.build_id,
            "session_id": self.session_id,
            "output_dir": self.output_dir.as_posix(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "artifacts": {
                name.value: self.artifacts.get(name, ArtifactResult(name=name)).to_dict()
                for name in ALL_ARTIFACTS
            },
        }

    def failed_artifacts(self) -> set[ArtifactName]:
        return {
            artifact
            for artifact, result in self.artifacts.items()
            if result.status == ArtifactStatus.FAILED
        }


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")

