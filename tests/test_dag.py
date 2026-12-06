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
    ReportStage,
    Top9SelectionStage,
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

    def test_run_fires_on_stage_progress_callback(self, sample_job_spec, tmp_path):
        """run() reports each stage starting then settling, in order.

        This is the contract the backend relies on to persist live job
        progress: one "running" event when a stage starts and one
        "completed"/"failed" event when it settles, with 0-based index and the
        total stage count.
        """
        from peptide_docking.dag import Stage

        class _OkStage(Stage):
            def __init__(self, name):
                self.name = name

            def validate(self, ctx):
                pass

            def run(self, ctx):
                pass

            def verify(self, ctx):
                pass

        job = JobRequest(**sample_job_spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="h",
            git_commit="c",
        )
        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "out",
            manifest=manifest,
        )

        dag = PipelineDAG()
        dag.add_stage(_OkStage("alpha"))
        dag.add_stage(_OkStage("beta"))

        events = []
        dag.run(ctx, on_stage=lambda name, i, total, status: events.append((name, i, total, status)))

        assert events == [
            ("alpha", 0, 2, "running"),
            ("alpha", 0, 2, "completed"),
            ("beta", 1, 2, "running"),
            ("beta", 1, 2, "completed"),
        ]

    def test_run_on_stage_reports_failure(self, sample_job_spec, tmp_path):
        """A stage that raises emits a 'failed' event before propagating."""
        from peptide_docking.dag import Stage

        class _BoomStage(Stage):
            name = "boom"

            def validate(self, ctx):
                pass

            def run(self, ctx):
                raise RuntimeError("kaboom")

            def verify(self, ctx):
                pass

        job = JobRequest(**sample_job_spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="h",
            git_commit="c",
        )
        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "out",
            manifest=manifest,
        )
        dag = PipelineDAG()
        dag.add_stage(_BoomStage())

        events = []
        with pytest.raises(RuntimeError, match="kaboom"):
            dag.run(ctx, on_stage=lambda *a: events.append(a))

        assert ("boom", 0, 1, "running") in events
        assert ("boom", 0, 1, "failed") in events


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


class TestTopSelectionAndReport:
    """
    Top-N selection and report over multiple clusters.

    The engine demo can only produce a single cluster (its few poses refine to
    near-identical structures), so the multi-cluster path -- best-scoring
    representative per cluster, clusters ranked by score, and the real score /
    cluster id / cluster count carried into the report -- is covered here with
    synthetic upstream artifacts.
    """

    def _context(self, sample_job_spec, tmp_path, top_complexes):
        spec = dict(sample_job_spec)
        spec["output"] = {"top_complexes": top_complexes}
        job = JobRequest(**spec)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )
        return ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "output",
            manifest=manifest,
        )

    def _seed_upstream(self, output_dir):
        """Three poses in two clusters, each pose carrying a distinct score."""
        flex = output_dir / "flexpeptide"
        flex.mkdir(parents=True, exist_ok=True)
        poses = {
            "pose_001_refined.pdb": 47.0,  # cluster 1, worse
            "pose_002_refined.pdb": 39.0,  # cluster 1, best in cluster 1
            "pose_003_refined.pdb": 42.0,  # cluster 2, alone
        }
        for name in poses:
            (flex / name).write_text("ATOM\nTER\nEND\n")

        (flex / "refinement_scores.json").write_text(
            json.dumps(
                {
                    "decoys_per_pose": 1,
                    "poses": [
                        {
                            "pose_index": i + 1,
                            "refined_pdb": str(flex / name),
                            "total_score": score,
                        }
                        for i, (name, score) in enumerate(poses.items())
                    ],
                }
            )
        )

        clustering = output_dir / "clustering"
        clustering.mkdir(parents=True, exist_ok=True)
        (clustering / "clusters.json").write_text(
            json.dumps(
                {
                    "num_poses": 3,
                    "num_clusters": 2,
                    "assignments": [
                        {"pose_id": 0, "pdb_path": str(flex / "pose_001_refined.pdb"), "cluster_id": 1},
                        {"pose_id": 1, "pdb_path": str(flex / "pose_002_refined.pdb"), "cluster_id": 1},
                        {"pose_id": 2, "pdb_path": str(flex / "pose_003_refined.pdb"), "cluster_id": 2},
                    ],
                }
            )
        )

    def test_selection_picks_best_per_cluster_ranked_by_score(
        self, sample_job_spec, tmp_path
    ):
        ctx = self._context(sample_job_spec, tmp_path, top_complexes=9)
        self._seed_upstream(ctx.output_dir)

        Top9SelectionStage().run(ctx)

        data = json.loads((ctx.output_dir / "top_selection" / "top_selection.json").read_text())
        assert data["num_clusters"] == 2
        assert data["num_selected"] == 2  # one representative per cluster

        selected = data["selected_poses"]
        # Rank 1 is the best score overall (39.0, cluster 1's best representative),
        # rank 2 is cluster 2 (42.0) -- not cluster 1's worse 47.0 pose.
        assert selected[0]["rank"] == 1
        assert selected[0]["score"] == 39.0
        assert selected[0]["pdb_path"].endswith("pose_002_refined.pdb")
        assert selected[0]["cluster_id"] == 1
        assert selected[1]["score"] == 42.0
        assert selected[1]["cluster_id"] == 2
        # The worse pose in cluster 1 is never selected as a representative.
        assert all(not p["pdb_path"].endswith("pose_001_refined.pdb") for p in selected)

    def test_selection_caps_at_top_complexes(self, sample_job_spec, tmp_path):
        ctx = self._context(sample_job_spec, tmp_path, top_complexes=1)
        self._seed_upstream(ctx.output_dir)

        Top9SelectionStage().run(ctx)

        data = json.loads((ctx.output_dir / "top_selection" / "top_selection.json").read_text())
        assert data["num_selected"] == 1
        assert data["selected_poses"][0]["score"] == 39.0  # the single best

    def test_report_carries_real_scores_and_cluster_counts(
        self, sample_job_spec, tmp_path
    ):
        ctx = self._context(sample_job_spec, tmp_path, top_complexes=9)
        self._seed_upstream(ctx.output_dir)

        Top9SelectionStage().run(ctx)
        ReportStage().run(ctx)

        report_dir = ctx.output_dir / "report"
        summary = json.loads((report_dir / "summary.json").read_text())
        assert summary["num_clusters"] == 2

        csv_text = (report_dir / "ranked_poses.csv").read_text()
        rows = [r.split(",") for r in csv_text.strip().splitlines()[1:]]
        # Real scores reach the score column -- not the old 0.0 placeholder.
        assert rows[0][2] == "39.0"
        assert rows[1][2] == "42.0"
        # cluster_id column is populated from the clustering stage.
        assert rows[0][3] == "1"
        assert rows[1][3] == "2"
