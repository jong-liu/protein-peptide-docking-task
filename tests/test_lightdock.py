"""
Unit tests for LightDock adapter and docking stages.
"""

import tempfile
from pathlib import Path

import pytest

from peptide_docking.adapters.lightdock import LightDockError, LightDockRunner
from peptide_docking.adapters.peptide import PeptidePreparationError, PeptideStructure
from peptide_docking.dag import ExecutionContext, LightDockStage, PeptidePrepStage
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import DockingConfig, JobRequest


class TestPeptideStructure:
    """Tests for PeptideStructure class."""

    def test_load_peptide_success(self):
        """Load valid peptide PDB."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        assert peptide.pdb_path == pdb_path
        assert peptide.has_chain("B")
        assert not peptide.has_chain("A")

    def test_load_peptide_missing_file(self):
        """Fail on missing peptide PDB."""
        pdb_path = Path("/nonexistent/peptide.pdb")

        with pytest.raises(PeptidePreparationError, match="not found"):
            PeptideStructure(pdb_path)

    def test_get_peptide_length(self):
        """Get residue count for peptide."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        assert peptide.get_chain_length("B") == 3  # 3 residues in test peptide

    def test_write_peptide(self):
        """Write peptide to output file."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "peptide_out.pdb"
            peptide.write(output_path)

            assert output_path.exists()
            assert output_path.stat().st_size > 0


class TestLightDockRunner:
    """Tests for LightDockRunner class."""

    def test_init_missing_receptor(self, tmp_path):
        """Fail if receptor PDB doesn't exist."""
        receptor_path = Path("/nonexistent/receptor.pdb")
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        with pytest.raises(LightDockError, match="not found"):
            LightDockRunner(receptor_path, peptide_path, config, tmp_path)

    def test_init_missing_peptide(self, tmp_path):
        """Fail if peptide PDB doesn't exist."""
        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path("/nonexistent/peptide.pdb")
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        with pytest.raises(LightDockError, match="not found"):
            LightDockRunner(receptor_path, peptide_path, config, tmp_path)

    def test_init_invalid_config(self, tmp_path):
        """Fail if docking config invalid (Pydantic validation)."""
        from pydantic import ValidationError

        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"

        # Pydantic validates config at schema level
        with pytest.raises(ValidationError, match="Input should be greater"):
            DockingConfig(swarms=0, glowworms=20, steps=50)  # Invalid: swarms=0

    def test_init_success(self, tmp_path):
        """Successfully initialize LightDockRunner."""
        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        runner = LightDockRunner(receptor_path, peptide_path, config, tmp_path)
        assert runner.working_dir.exists()


class TestPeptidePrepStage:
    """Tests for PeptidePrepStage in DAG."""

    def test_stage_validate_missing_pdb(self, sample_job_spec, tmp_path):
        """Validation fails if peptide PDB doesn't exist."""
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["peptide"]["source"] = "pdb"
        job_spec_dict["peptide"]["path"] = "/nonexistent/peptide.pdb"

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

        stage = PeptidePrepStage()
        with pytest.raises(ValueError, match="not found"):
            stage.validate(ctx)

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips actual execution."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["peptide"]["source"] = "pdb"
        job_spec_dict["peptide"]["path"] = str(pdb_path)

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
            dry_run=True,  # Dry-run mode
        )

        stage = PeptidePrepStage()
        stage.validate(ctx)  # Should pass
        stage.run(ctx)  # Should do nothing
        stage.verify(ctx)  # Should pass (dry-run)

        # No prepared peptide should be created
        assert not (ctx.output_dir / "peptide_prepared.pdb").exists()


class TestLightDockStage:
    """Tests for LightDockStage in DAG."""

    def test_stage_validate_missing_prepared_pdb(
        self, sample_job_spec, tmp_path
    ):
        """Validation fails if prepared PDBs don't exist."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["receptor"]["source"] = "pdb"
        job_spec_dict["receptor"]["path"] = str(pdb_path)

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

        stage = LightDockStage()
        # Should fail because prepared PDBs don't exist
        with pytest.raises(ValueError, match="not found"):
            stage.validate(ctx)

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips actual docking execution."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_pdb = Path(__file__).parent / "fixtures" / "test_peptide.pdb"

        # Create prepared PDBs
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        import shutil
        shutil.copy(receptor_pdb, output_dir / "receptor_prepared.pdb")
        shutil.copy(peptide_pdb, output_dir / "peptide_prepared.pdb")

        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["receptor"]["source"] = "pdb"
        job_spec_dict["receptor"]["path"] = str(receptor_pdb)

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
            dry_run=True,  # Dry-run mode
        )

        stage = LightDockStage()
        stage.validate(ctx)  # Should pass
        stage.run(ctx)  # Should do nothing (dry-run, LightDock not installed)
        stage.verify(ctx)  # Should pass (dry-run)
