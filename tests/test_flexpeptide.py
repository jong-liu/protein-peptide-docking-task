"""
Unit tests for FlexPepDock adapter and refinement stages.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from peptide_docking.adapters.flexpeptide import (
    FlexPepDockError,
    FlexPepDockRunner,
    ScoreParser,
)
from peptide_docking.adapters.peptide import PeptidePreparationError, prepare_peptide
from peptide_docking.dag import (
    ExecutionContext,
    FlexPepDockStage,
    PoseFilteringStage,
)
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest


class TestSequencePeptidePreparation:
    """Tests for the sequence-derived extended conformer contract."""

    def test_peptidebuilder_generates_chain_b_pdb(self, tmp_path):
        script = Path(__file__).resolve().parents[1] / "scripts" / "build_peptide_from_sequence.py"
        output = tmp_path / "peptide_init_00.pdb"
        summary = tmp_path / "peptide_init_00.json"

        result = subprocess.run(
            [
                sys.executable,
                str(script),
                "--sequence",
                "RRWQWRMKKLG",
                "--output",
                str(output),
                "--chain",
                "B",
                "--json-out",
                str(summary),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        assert result.returncode == 0, result.stderr
        assert output.is_file()
        atom_lines = [line for line in output.read_text().splitlines() if line.startswith("ATOM")]
        assert atom_lines
        assert {line[21] for line in atom_lines} == {"B"}
        assert summary.is_file()

    def test_sequence_generation_requires_exactly_one_conformer(self, tmp_path):
        with pytest.raises(PeptidePreparationError, match="exactly one"):
            prepare_peptide(
                source_pdb=None,
                sequence="RRWQWRMKKLG",
                output_path=tmp_path / "peptide_init_00.pdb",
                conformer_count=8,
                validate_chain="B",
            )


class TestFlexPepDockRunner:
    """Tests for FlexPepDockRunner class."""

    def test_init_missing_receptor(self, tmp_path):
        """Fail if receptor PDB doesn't exist."""
        from peptide_docking.schema import RefinementConfig

        receptor_path = Path("/nonexistent/receptor.pdb")
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = RefinementConfig(decoys_per_pose=1, max_workers=4)

        with pytest.raises(FlexPepDockError, match="not found"):
            FlexPepDockRunner(receptor_path, peptide_path, config, tmp_path)

    def test_init_success(self, tmp_path):
        """Successfully initialize FlexPepDockRunner."""
        from peptide_docking.schema import RefinementConfig

        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = RefinementConfig(decoys_per_pose=1, max_workers=4)

        runner = FlexPepDockRunner(receptor_path, peptide_path, config, tmp_path)
        assert runner.working_dir.exists()

    def test_refine_pose_rejects_non_complex(self, tmp_path):
        """
        A single-body structure is not refinable and must be rejected.

        This replaces an earlier test that fed the receptor alone to
        refine_pose and asserted it got a file back. That only passed because
        the adapter was a stub which copied its input and returned a
        hardcoded score of -50.0. FlexPepDock refines a receptor+peptide
        complex and selects the peptide by chain, so a receptor-only input has
        no peptide to refine and the adapter now says so instead of inventing
        a result.
        """
        from peptide_docking.schema import RefinementConfig

        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = RefinementConfig(decoys_per_pose=1, max_workers=4)

        runner = FlexPepDockRunner(receptor_path, peptide_path, config, tmp_path)

        with pytest.raises(FlexPepDockError):
            runner.refine_pose(receptor_path, 0)

    def test_refine_pose_missing_input(self, tmp_path):
        """A missing pose file is reported, not skipped."""
        from peptide_docking.schema import RefinementConfig

        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = RefinementConfig(decoys_per_pose=1, max_workers=4)

        runner = FlexPepDockRunner(receptor_path, peptide_path, config, tmp_path)

        with pytest.raises(FlexPepDockError, match="Input pose not found"):
            runner.refine_pose(tmp_path / "ghost.pdb", 0)


class TestScoreParser:
    """Tests for ScoreParser class."""

    def test_consensus_score_mean(self):
        """Compute mean consensus score."""
        scores = [-50.0, -48.0, -52.0]
        result = ScoreParser.consensus_score(scores, method="mean")
        assert abs(result - (-50.0)) < 0.01

    def test_consensus_score_median(self):
        """Compute median consensus score."""
        scores = [-50.0, -48.0, -52.0]
        result = ScoreParser.consensus_score(scores, method="median")
        assert result == -50.0

    def test_consensus_score_min(self):
        """Compute minimum consensus score."""
        scores = [-50.0, -48.0, -52.0]
        result = ScoreParser.consensus_score(scores, method="min")
        assert result == -52.0

    def test_consensus_score_empty(self):
        """Handle empty score list."""
        result = ScoreParser.consensus_score([], method="mean")
        assert result == 0.0


class TestPoseFilteringStage:
    """Tests for PoseFilteringStage in DAG."""

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips filtering."""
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
            output_dir=tmp_path / "output",
            manifest=manifest,
            dry_run=True,
        )

        stage = PoseFilteringStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)


class TestFlexPepDockStage:
    """Tests for FlexPepDockStage in DAG."""

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips refinement."""
        import shutil

        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_pdb = Path(__file__).parent / "fixtures" / "test_peptide.pdb"

        # Setup output directory with necessary files
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        filtered_dir = output_dir / "filtered_poses"
        filtered_dir.mkdir(parents=True)

        # Create dummy filtered poses
        for i in range(3):
            pose_file = filtered_dir / f"pose_{i:03d}.pdb"
            shutil.copy(receptor_pdb, pose_file)

        # Create prepared PDBs
        shutil.copy(receptor_pdb, output_dir / "receptor_prepared.pdb")
        shutil.copy(peptide_pdb, output_dir / "peptide_prepared.pdb")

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

        stage = FlexPepDockStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)

    def test_stage_skipped_when_refinement_disabled(self, sample_job_spec, tmp_path):
        """refinement.enabled=False skips the stage without running Rosetta.

        No filtered poses are created on purpose: a disabled refinement must not
        even require them, and verify() must accept the empty flexpeptide dir as
        a legitimate skip (DISABLED_NOTE recorded), so downstream clustering can
        fall back to the rigid-body poses.
        """
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)

        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["refinement"] = {"enabled": False}
        job = JobRequest(**job_spec_dict)
        assert job.refinement.enabled is False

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
            dry_run=False,
        )

        stage = FlexPepDockStage()
        stage.validate(ctx)  # must not raise despite no filtered_poses
        stage.run(ctx)
        stage.verify(ctx)  # must not raise despite no refined poses

        assert FlexPepDockStage.DISABLED_NOTE in manifest.warnings
        # The stage produced no flexpeptide artifacts.
        assert not (output_dir / "flexpeptide").exists()

    def test_refinement_enabled_defaults_true(self):
        """Omitting the flag preserves the pre-existing (refine) behavior."""
        job = JobRequest(
            job_id="t",
            receptor={"chain": "A", "source": "pdb", "path": "r.pdb"},
            peptide={"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
        )
        assert job.refinement.enabled is True
