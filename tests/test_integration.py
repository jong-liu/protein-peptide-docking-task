"""
Unit tests for Report generation and end-to-end integration.
"""

import json
import tempfile
from pathlib import Path

import pytest

from peptide_docking.adapters.report import ReportGenerator
from peptide_docking.dag import ExecutionContext, ReportStage, PipelineDAG, build_default_dag
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest


class TestReportGenerator:
    """Tests for ReportGenerator class."""

    def test_init_creates_directory(self, tmp_path):
        """Initialize reporter and create directory."""
        reporter = ReportGenerator(tmp_path)
        assert reporter.report_dir.exists()
        assert reporter.report_dir == tmp_path / "report"

    def test_generate_ranked_poses_csv(self, tmp_path):
        """Generate CSV with ranked poses."""
        reporter = ReportGenerator(tmp_path)

        pose_data = [
            {"rank": 1, "pdb_path": "/path/to/pose1.pdb", "score": -50.0, "cluster_id": 1},
            {"rank": 2, "pdb_path": "/path/to/pose2.pdb", "score": -48.0, "cluster_id": 1},
            {"rank": 3, "pdb_path": "/path/to/pose3.pdb", "score": -40.0, "cluster_id": 2},
        ]

        csv_path = reporter.generate_ranked_poses_csv(pose_data)
        assert csv_path.exists()
        assert csv_path.name == "ranked_poses.csv"

        # Verify CSV content
        with open(csv_path, "r") as f:
            lines = f.readlines()
            assert len(lines) == 4  # Header + 3 poses

    def test_generate_summary_json(self, tmp_path):
        """Generate JSON summary report."""
        reporter = ReportGenerator(tmp_path)

        summary_path = reporter.generate_summary_json(
            job_id="test_job",
            num_poses_total=10,
            num_poses_selected=3,
            num_clusters=2,
        )

        assert summary_path.exists()

        # Verify JSON content
        with open(summary_path, "r") as f:
            data = json.load(f)
            assert data["job_id"] == "test_job"
            assert data["num_poses_total"] == 10
            assert data["num_poses_selected"] == 3

    def test_copy_top_poses(self, tmp_path):
        """Copy poses to report directory."""
        # Create dummy PDB files
        pose_dir = tmp_path / "poses_src"
        pose_dir.mkdir()

        for i in range(3):
            pdb_file = pose_dir / f"pose_{i}.pdb"
            pdb_file.write_text(f"Dummy PDB content {i}")

        # Copy poses
        reporter = ReportGenerator(tmp_path)
        pose_data = [
            {"rank": i + 1, "pdb_path": str(pose_dir / f"pose_{i}.pdb")}
            for i in range(3)
        ]

        copied_files = reporter.copy_top_poses(pose_data)
        assert len(copied_files) == 3
        assert all(f.exists() for f in copied_files)
        assert all(f.parent.name == "poses" for f in copied_files)


class TestReportStage:
    """Tests for ReportStage."""

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips report generation."""
        import shutil

        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        # Setup output directory with top_selection data
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        selection_dir = output_dir / "top_selection"
        selection_dir.mkdir(parents=True)

        # Create dummy selection data
        selection_data = {
            "num_selected": 2,
            "top_complexes": 9,
            "selected_poses": [
                {"rank": 1, "pdb_path": str(receptor_pdb)},
                {"rank": 2, "pdb_path": str(receptor_pdb)},
            ],
        }

        with open(selection_dir / "top_selection.json", "w") as f:
            json.dump(selection_data, f)

        job_spec_dict = sample_job_spec.copy()
        job = JobRequest(**job_spec_dict)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=__import__("datetime").datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=output_dir,
            manifest=manifest,
            dry_run=True,
        )

        stage = ReportStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)


class TestEndToEndPipeline:
    """End-to-end integration tests."""

    def test_dag_creation(self):
        """Test DAG creation with all stages."""
        dag = build_default_dag()
        stage_names = dag.stage_names()

        # Verify all 11 stages present
        assert len(stage_names) == 11
        assert stage_names[0] == "input-validation"
        assert stage_names[10] == "report"

    def test_dag_creation(self):
        """Test DAG creation with all stages."""
        dag = build_default_dag()
        stage_names = dag.stage_names()

        # Verify all 11 stages present
        assert len(stage_names) == 11
        assert stage_names[0] == "input-validation"
        assert stage_names[10] == "report"

    def test_pipeline_dag_topology(self):
        """Test DAG stage ordering (topological)."""
        dag = build_default_dag()
        stage_names = dag.stage_names()

        expected_order = [
            "input-validation",
            "receptor-prep",
            "peptide-prep",
            "constraint-gen",
            "lightdock",
            "pose-filtering",
            "flexpeptide-dock",
            "scoring-qc",
            "rmsd-clustering",
            "top-9-selection",
            "report",
        ]

        assert stage_names == expected_order
