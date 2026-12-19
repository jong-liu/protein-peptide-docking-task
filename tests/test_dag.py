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
    ScoringQCStage,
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
        assert len(names) == 12
        assert names[0] == "input-validation"
        assert names[-1] == "report"
        # The rigid-body complex export sits between pose filtering and refinement.
        assert names.index("lightdock-complex-export") == names.index("pose-filtering") + 1
        assert names.index("lightdock-complex-export") < names.index("flexpeptide-dock")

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
            assert len(manifest.stages) == 12
            # Validation should pass for valid spec
            assert manifest.stages[0].status == StageStatus.SKIPPED

    def _seed_lightdock_poses(self, output_dir, n=12):
        """Create n ranked LightDock complex poses + ranking.json."""
        poses_dir = output_dir / "lightdock" / "poses"
        poses_dir.mkdir(parents=True, exist_ok=True)
        ranking = []
        for i in range(1, n + 1):
            name = f"pose_{i:03d}.pdb"
            (poses_dir / name).write_text(
                "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n"
                "ATOM      2  CA  GLY B   1       1.000   1.000   1.000  1.00  0.00           C\n"
                "END\n"
            )
            ranking.append({"pose": name, "score": float(100 - i)})
        import json as _json

        (poses_dir / "ranking.json").write_text(_json.dumps(ranking))

    def test_lightdock_export_runs_when_refinement_disabled(self, sample_job_spec, tmp_path):
        """refinement off -> top-N ranked LightDock complexes land in a folder."""
        from peptide_docking.dag import LightDockComplexExportStage

        output_dir = tmp_path / "out"
        output_dir.mkdir(parents=True)
        self._seed_lightdock_poses(output_dir, n=12)

        spec = sample_job_spec.copy()
        spec["refinement"] = {"enabled": False}
        spec["output"] = {"top_complexes": 9}
        job = JobRequest(**spec)
        manifest = ManifestRecord(job_id=job.job_id, created_at=datetime.utcnow(), input_hash="h", git_commit="c")
        ctx = ExecutionContext(job_spec=job, working_dir=tmp_path / "w", output_dir=output_dir, manifest=manifest)

        stage = LightDockComplexExportStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)

        folder = output_dir / LightDockComplexExportStage.OUTPUT_DIRNAME
        complexes = sorted(folder.glob("complex_*.pdb"))
        assert len(complexes) == 9  # capped at top_complexes, not all 12
        assert (folder / "complex_01.pdb").exists()
        assert (folder / "complex_09.pdb").exists()
        # Index CSV present with a header + 9 rows.
        rows = (folder / "complexes.csv").read_text().strip().splitlines()
        assert rows[0] == "rank,filename,source_pose,lightdock_score"
        assert len(rows) == 1 + 9
        # Best pose (pose_001, highest score) maps to complex_01.
        assert "pose_001.pdb" in rows[1]
        # Exported files are still receptor(A)+peptide(B) complexes.
        chains = {line[21] for line in (folder / "complex_01.pdb").read_text().splitlines() if line.startswith("ATOM")}
        assert chains == {"A", "B"}

    def test_lightdock_export_noop_when_refinement_enabled(self, sample_job_spec, tmp_path):
        """refinement on -> export is a no-op (refined poses are the deliverable)."""
        from peptide_docking.dag import LightDockComplexExportStage

        output_dir = tmp_path / "out"
        output_dir.mkdir(parents=True)
        self._seed_lightdock_poses(output_dir, n=5)

        spec = sample_job_spec.copy()
        spec["refinement"] = {"enabled": True}
        job = JobRequest(**spec)
        manifest = ManifestRecord(job_id=job.job_id, created_at=datetime.utcnow(), input_hash="h", git_commit="c")
        ctx = ExecutionContext(job_spec=job, working_dir=tmp_path / "w", output_dir=output_dir, manifest=manifest)

        stage = LightDockComplexExportStage()
        stage.run(ctx)
        stage.verify(ctx)
        assert not (output_dir / LightDockComplexExportStage.OUTPUT_DIRNAME).exists()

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

    def test_selection_picks_best_per_cluster_ranked_by_score(self, sample_job_spec, tmp_path):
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

    def test_report_carries_real_scores_and_cluster_counts(self, sample_job_spec, tmp_path):
        ctx = self._context(sample_job_spec, tmp_path, top_complexes=9)
        self._seed_upstream(ctx.output_dir)

        Top9SelectionStage().run(ctx)
        ReportStage().run(ctx)

        report_dir = ctx.output_dir / "report"
        summary = json.loads((report_dir / "summary.json").read_text())
        assert summary["num_clusters"] == 2
        # These seeded scores are FlexPepDock refined energies.
        assert summary["score_type"] == "flexpepdock_total_score"

        csv_text = (report_dir / "ranked_poses.csv").read_text()
        header = csv_text.splitlines()[0].split(",")
        assert header == ["rank", "pdb_path", "score", "score_type", "cluster_id", "file_size_kb"]
        rows = [r.split(",") for r in csv_text.strip().splitlines()[1:]]
        # Real scores reach the score column -- not the old 0.0 placeholder.
        assert rows[0][2] == "39.0"
        assert rows[1][2] == "42.0"
        # Score type labels the column so it cannot be mistaken for a LightDock score.
        assert rows[0][3] == "flexpepdock_total_score"
        # cluster_id column (now shifted right by the score_type column).
        assert rows[0][4] == "1"
        assert rows[1][4] == "2"

    def test_report_uses_lightdock_score_when_refinement_off(self, sample_job_spec, tmp_path):
        """With refinement off, the rigid-body LightDock score fills the report,
        labelled as such, and ranked highest-first (LightDock: higher = better)."""
        import json as _json

        job_dict = sample_job_spec.copy()
        job_dict["refinement"] = {"enabled": False}
        ctx = self._context(job_dict, tmp_path, top_complexes=9)

        # Seed filtered poses + a LightDock score map (no flexpeptide dir).
        filtered = ctx.output_dir / "filtered_poses"
        filtered.mkdir(parents=True, exist_ok=True)
        ld = {"pose_000.pdb": 14.1, "pose_001.pdb": 9.0, "pose_002.pdb": 11.5}
        for name in ld:
            (filtered / name).write_text("ATOM\nTER\nEND\n")
        (filtered / "scores.json").write_text(
            _json.dumps({n: {"lightdock_score": s, "source_pose": n} for n, s in ld.items()})
        )
        clustering = ctx.output_dir / "clustering"
        clustering.mkdir(parents=True, exist_ok=True)
        (clustering / "clusters.json").write_text(
            _json.dumps(
                {
                    "num_poses": 3,
                    "num_clusters": 3,
                    "assignments": [
                        {"pose_id": 0, "pdb_path": str(filtered / "pose_000.pdb"), "cluster_id": 1},
                        {"pose_id": 1, "pdb_path": str(filtered / "pose_001.pdb"), "cluster_id": 2},
                        {"pose_id": 2, "pdb_path": str(filtered / "pose_002.pdb"), "cluster_id": 3},
                    ],
                }
            )
        )

        Top9SelectionStage().run(ctx)
        ReportStage().run(ctx)

        summary = json.loads((ctx.output_dir / "report" / "summary.json").read_text())
        assert summary["score_type"] == "lightdock_rigid_body"

    def test_selection_prefers_consensus_ranking_when_available(self, sample_job_spec, tmp_path):
        """If scoring-qc emitted consensus scores, they drive ranking order."""
        import json as _json

        ctx = self._context(sample_job_spec, tmp_path, top_complexes=2)
        filtered = ctx.output_dir / "filtered_poses"
        filtered.mkdir(parents=True, exist_ok=True)

        # Raw LightDock would rank pose_000 above pose_001 (higher is better).
        for name in ("pose_000.pdb", "pose_001.pdb"):
            (filtered / name).write_text("ATOM\nTER\nEND\n")
        (filtered / "scores.json").write_text(
            _json.dumps(
                {
                    "pose_000.pdb": {"lightdock_score": 50.0, "source_pose": "pose_001.pdb"},
                    "pose_001.pdb": {"lightdock_score": 10.0, "source_pose": "pose_002.pdb"},
                }
            )
        )

        # But scoring-qc consensus prefers pose_001.
        scoring = ctx.output_dir / "scoring"
        scoring.mkdir(parents=True, exist_ok=True)
        (scoring / "consensus_scores.json").write_text(
            _json.dumps(
                {
                    "consensus_type": "normalized_consensus",
                    "rows": [
                        {"pose_name": "pose_001.pdb", "consensus_score": 0.95},
                        {"pose_name": "pose_000.pdb", "consensus_score": 0.10},
                    ],
                }
            )
        )

        clustering = ctx.output_dir / "clustering"
        clustering.mkdir(parents=True, exist_ok=True)
        (clustering / "clusters.json").write_text(
            _json.dumps(
                {
                    "num_poses": 2,
                    "num_clusters": 2,
                    "assignments": [
                        {"pose_id": 0, "pdb_path": str(filtered / "pose_000.pdb"), "cluster_id": 1},
                        {"pose_id": 1, "pdb_path": str(filtered / "pose_001.pdb"), "cluster_id": 2},
                    ],
                }
            )
        )

        Top9SelectionStage().run(ctx)
        data = _json.loads((ctx.output_dir / "top_selection" / "top_selection.json").read_text())
        assert Path(data["selected_poses"][0]["pdb_path"]).name == "pose_001.pdb"
        assert data["selected_poses"][0]["ranking_score_type"] == "normalized_consensus"


class TestScoringQCStage:
    """Consensus scoring output contracts."""

    def _context(self, sample_job_spec, tmp_path):
        job = JobRequest(**sample_job_spec)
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

    def test_scoring_writes_consensus_artifacts(self, sample_job_spec, tmp_path):
        ctx = self._context(sample_job_spec, tmp_path)

        filtered = ctx.output_dir / "filtered_poses"
        filtered.mkdir(parents=True, exist_ok=True)
        for i in range(3):
            (filtered / f"pose_{i:03d}.pdb").write_text("ATOM\nTER\nEND\n")
        (filtered / "scores.json").write_text(
            json.dumps(
                {
                    "pose_000.pdb": {"lightdock_score": 5.0, "source_pose": "pose_001.pdb"},
                    "pose_001.pdb": {"lightdock_score": 15.0, "source_pose": "pose_002.pdb"},
                    "pose_002.pdb": {"lightdock_score": 25.0, "source_pose": "pose_003.pdb"},
                }
            )
        )

        stage = ScoringQCStage()
        stage.run(ctx)
        stage.verify(ctx)

        scoring = ctx.output_dir / "scoring"
        audit = json.loads((scoring / "consensus_scores.json").read_text())
        assert audit["consensus_type"] == "normalized_consensus"
        assert len(audit["rows"]) == 3
        assert all(0.0 <= row["consensus_score"] <= 1.0 for row in audit["rows"])
        assert (scoring / "ranking_audit.csv").exists()
