"""
Execution manifest and artifact tracking for docking runs.

Provides:
- ManifestRecord: Complete run metadata and artifact inventory
- ArtifactRecord: Individual artifact (file) tracking with hash
- Stage state machine: CREATED → VALIDATING → RUNNING → COMPLETED/FAILED
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, Union


class StageStatus(str, Enum):
    """Pipeline stage execution status."""

    CREATED = "created"
    VALIDATING = "validating"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class ArtifactRecord:
    """Record of a generated artifact (file + metadata)."""

    path: str
    stage: str
    sha256: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    description: str = ""
    file_size_bytes: Optional[int] = None

    def to_dict(self) -> dict:
        """Serialize to dict (convert datetime to ISO string)."""
        d = asdict(self)
        d["created_at"] = self.created_at.isoformat()
        return d

    @classmethod
    def compute_hash(cls, file_path: Path) -> str:
        """Compute SHA256 hash of a file."""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                sha256.update(chunk)
        return sha256.hexdigest()

    @classmethod
    def from_file(
        cls, file_path: Union[str, Path], stage: str, description: str = ""
    ) -> "ArtifactRecord":
        """Create artifact record from file on disk.

        Accepts a str as well as a Path: nearly every call site in dag.py passes
        str(...), which previously raised "'str' object has no attribute 'stat'"
        and aborted the stage that was recording the artifact.
        """
        file_path = Path(file_path)
        sha256 = cls.compute_hash(file_path)
        return cls(
            path=str(file_path),
            stage=stage,
            sha256=sha256,
            description=description,
            file_size_bytes=file_path.stat().st_size,
        )


@dataclass
class StageRecord:
    """Record of a single pipeline stage execution."""

    stage_name: str
    status: StageStatus
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    @property
    def duration_seconds(self) -> Optional[float]:
        """Duration in seconds if stage completed."""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        return None

    def to_dict(self) -> dict:
        """Serialize to dict."""
        d = asdict(self)
        d["status"] = self.status.value
        if self.started_at:
            d["started_at"] = self.started_at.isoformat()
        if self.completed_at:
            d["completed_at"] = self.completed_at.isoformat()
        return d


@dataclass
class ManifestRecord:
    """
    Complete execution manifest for a docking run.

    Tracks:
    - Input job metadata
    - All execution stages and their status
    - Generated artifacts with hashes
    - Tool versions and environment
    - Warnings and errors
    """

    job_id: str
    created_at: datetime
    input_hash: str
    git_commit: str

    # Optional environment info
    container_digest: Optional[str] = None
    tool_versions: dict = field(default_factory=dict)

    # Execution tracking
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    stages: list[StageRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    # Optional fields for reproducibility
    output_directory: Optional[str] = None
    completed_at: Optional[datetime] = None

    @property
    def status(self) -> StageStatus:
        """Overall manifest status based on stage results."""
        if not self.stages:
            return StageStatus.CREATED

        # If any stage failed
        if any(s.status == StageStatus.FAILED for s in self.stages):
            return StageStatus.FAILED

        # If all stages completed
        if all(s.status == StageStatus.COMPLETED for s in self.stages):
            return StageStatus.COMPLETED

        # If any stage is running
        if any(s.status == StageStatus.RUNNING for s in self.stages):
            return StageStatus.RUNNING

        # Default to validating if any are validating
        if any(s.status == StageStatus.VALIDATING for s in self.stages):
            return StageStatus.VALIDATING

        return StageStatus.CREATED

    def add_stage(self, stage_name: str) -> StageRecord:
        """Add and return a new stage record."""
        stage = StageRecord(stage_name=stage_name, status=StageStatus.CREATED)
        self.stages.append(stage)
        return stage

    def get_stage(self, stage_name: str) -> Optional[StageRecord]:
        """Get stage record by name."""
        for stage in self.stages:
            if stage.stage_name == stage_name:
                return stage
        return None

    def add_artifact(
        self,
        file_path: Union[str, Path],
        stage: str,
        description: str = "",
        compute_hash: bool = True,
    ) -> ArtifactRecord:
        """Add an artifact record. Accepts a str path as well as a Path."""
        file_path = Path(file_path)
        if compute_hash:
            artifact = ArtifactRecord.from_file(file_path, stage, description)
        else:
            artifact = ArtifactRecord(
                path=str(file_path),
                stage=stage,
                description=description,
                file_size_bytes=file_path.stat().st_size if file_path.exists() else None,
            )
        self.artifacts.append(artifact)
        return artifact

    def to_dict(self) -> dict:
        """Serialize to dict."""
        d = {
            "job_id": self.job_id,
            "created_at": self.created_at.isoformat(),
            "input_hash": self.input_hash,
            "git_commit": self.git_commit,
            "status": self.status.value,
            "container_digest": self.container_digest,
            "tool_versions": self.tool_versions,
            "artifacts": [a.to_dict() for a in self.artifacts],
            "stages": [s.to_dict() for s in self.stages],
            "warnings": self.warnings,
            "errors": self.errors,
            "output_directory": self.output_directory,
        }
        if self.completed_at:
            d["completed_at"] = self.completed_at.isoformat()
        return d

    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.to_dict(), indent=2)

    def save(self, output_path: Path) -> None:
        """Save manifest to JSON file."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(self.to_json())

    @classmethod
    def load(cls, manifest_path: Path) -> "ManifestRecord":
        """Load manifest from JSON file."""
        with open(manifest_path, "r") as f:
            data = json.load(f)

        # Convert ISO datetime strings back to datetime objects
        data["created_at"] = datetime.fromisoformat(data["created_at"])
        if data.get("completed_at"):
            data["completed_at"] = datetime.fromisoformat(data["completed_at"])

        # Remove computed status field (not a constructor parameter)
        data.pop("status", None)

        # Reconstruct nested objects
        artifacts = [
            ArtifactRecord(
                path=a["path"],
                stage=a["stage"],
                sha256=a.get("sha256"),
                created_at=datetime.fromisoformat(a["created_at"]),
                description=a.get("description", ""),
                file_size_bytes=a.get("file_size_bytes"),
            )
            for a in data.pop("artifacts", [])
        ]

        stages = [
            StageRecord(
                stage_name=s["stage_name"],
                status=StageStatus(s["status"]),
                started_at=datetime.fromisoformat(s["started_at"])
                if s.get("started_at")
                else None,
                completed_at=datetime.fromisoformat(s["completed_at"])
                if s.get("completed_at")
                else None,
                error_message=s.get("error_message"),
                warnings=s.get("warnings", []),
            )
            for s in data.pop("stages", [])
        ]

        manifest = cls(**data)
        manifest.artifacts = artifacts
        manifest.stages = stages
        return manifest
