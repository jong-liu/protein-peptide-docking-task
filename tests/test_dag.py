"""
Unit tests for manifest and DAG modules.
"""

import json
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from peptide_docking.dag import (
    ExecutionContext,
    InputValidationStage,
    PipelineDAG,
    build_default_dag,
)
from peptide_docking.manifest import ArtifactRecord, ManifestRecord, StageStatus
from peptide_docking.schema import JobRequest


class TestManifestRecord:
    """Tests for ManifestRecord."""

    def test_manifest_creation(self):
        """Create manifest with basic fields."""
        manifest = ManifestRecord(
            job_id="test-001",
            created_at=datetime.utcnow(),
            input_hash="abc123",
            git_commit="HEAD",
        )
        assert manifest.job_id == "test-001"
        assert manifest.status == StageStatus.CREATED

    def test_manifest_add_stage(self):
        """Add stages to manifest."""
        manifest = ManifestRecord(
            job_id="test-001",
            created_at=datetime.utcnow(),
            input_hash="abc123",
            git_commit="HEAD",
        )
        stage1 = manifest.add_stage("input-validation")
        stage2 = manifest.add_stage("receptor-prep")

        assert len(manifest.stages) == 2
        assert stage1.stage_name == "input-validation"
        assert manifest.get_stage("receptor-prep") == stage2

    def test_manifest_serialize(self):
        """Serialize manifest to JSON."""
        manifest = ManifestRecord(
            job_id="test-001",
            created_at=datetime.utcnow(),
            input_hash="abc123",
            git_commit="HEAD",
        )
        manifest.add_stage("input-validation")

        d = manifest.to_dict()
        assert d["job_id"] == "test-001"
        assert len(d["stages"]) == 1

        json_str = manifest.to_json()
        assert isinstance(json_str, str)
        assert "test-001" in json_str


class TestArtifactRecord:
    """Tests for ArtifactRecord."""

    def test_artifact_creation(self):
        """Create artifact record."""
        artifact = ArtifactRecord(
            path="output.pdb",
            stage="receptor-prep",
            description="Processed receptor",
        )
        assert artifact.path == "output.pdb"
        assert artifact.stage == "receptor-prep"

    def test_artifact_hash_computation(self, tmp_path):
        """Compute SHA256 hash of file."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")

        artifact = ArtifactRecord.from_file(test_file, "test-stage")
        assert artifact.sha256 is not None
        assert len(artifact.sha256) == 64  # SHA256 hex string length
        assert artifact.file_size_bytes == len("test content")


class TestPipelineDAG:
    """Tests for PipelineDAG."""

    def test_dag_creation(self):
        """Create DAG and add stages."""
        dag = PipelineDAG(name="test-dag")
        stage = InputValidationStage()
        dag.add_stage(stage)

        assert len(dag.stages) == 1
        assert dag.get_stage("input-validation") == stage

    def test_dag_stage_names(self):
        """Get ordered stage names."""
        dag = build_default_dag()
        names = dag.stage_names()
        assert len(names) == 11
        assert names[0] == "input-validation"
        assert names[-1] == "report"

    def test_dag_dry_run(self, sample_job_spec):
        """Execute DAG in dry-run mode."""
        job = JobRequest(**sample_job_spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="test-hash",
            git_commit="test-commit",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            ctx = ExecutionContext(
                job_spec=job,
                working_dir=tmpdir / "work",
                output_dir=tmpdir / "output",
                manifest=manifest,
                dry_run=True,
            )

            dag = build_default_dag()
            dag.dry_run(ctx)

            # Check stages were added to manifest
            assert len(manifest.stages) == 11
            # Validation should pass for valid spec
            assert manifest.stages[0].status == StageStatus.SKIPPED


class TestExecutionContext:
    """Tests for ExecutionContext."""

    def test_context_creation(self, sample_job_spec):
        """Create execution context."""
        job = JobRequest(**sample_job_spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            ctx = ExecutionContext(
                job_spec=job,
                working_dir=tmpdir / "work",
                output_dir=tmpdir / "output",
                manifest=manifest,
            )

            assert ctx.working_dir.exists()
            assert ctx.output_dir.exists()
            assert ctx.dry_run is False

    def test_context_dry_run_flag(self, sample_job_spec):
        """Dry-run flag in context."""
        job = JobRequest(**sample_job_spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            ctx = ExecutionContext(
                job_spec=job,
                working_dir=tmpdir / "work",
                output_dir=tmpdir / "output",
                manifest=manifest,
                dry_run=True,
            )

            assert ctx.dry_run is True
