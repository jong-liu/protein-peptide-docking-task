"""
Unit tests for receptor preparation adapter and ReceptorPrepStage.
"""

import tempfile
from pathlib import Path

import pytest

from peptide_docking.adapters.receptor import (
    ReceptorPreparationError,
    ReceptorStructure,
    prepare_receptor,
)
from peptide_docking.dag import ExecutionContext, ReceptorPrepStage
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest


class TestReceptorStructure:
    """Tests for ReceptorStructure class."""

    def test_load_receptor_success(self):
        """Load valid receptor PDB."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        receptor = ReceptorStructure(pdb_path)

        assert receptor.pdb_path == pdb_path
        assert receptor.has_chain("A")
        assert receptor.has_chain("B")
        assert not receptor.has_chain("C")

    def test_load_receptor_missing_file(self):
        """Fail on missing PDB file."""
        pdb_path = Path("/nonexistent/receptor.pdb")

        with pytest.raises(ReceptorPreparationError, match="not found"):
            ReceptorStructure(pdb_path)

    def test_get_chain_length(self):
        """Get residue count for chain."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        receptor = ReceptorStructure(pdb_path)

        assert receptor.get_chain_length("A") == 2  # 2 residues in chain A
        assert receptor.get_chain_length("B") == 1  # 1 residue in chain B

    def test_nonexistent_chain_error(self):
        """Fail on nonexistent chain."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        receptor = ReceptorStructure(pdb_path)

        with pytest.raises(ReceptorPreparationError, match="not found"):
            receptor.get_chain_length("Z")

    def test_get_residue_numbers(self):
        """Get residue sequence numbers."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        receptor = ReceptorStructure(pdb_path)

        residues_a = receptor.get_residue_numbers("A")
        assert len(residues_a) == 2
        assert 1 in residues_a and 2 in residues_a


class TestPrepareReceptor:
    """Tests for prepare_receptor function."""

    def test_prepare_with_validation(self):
        """Prepare receptor with chain validation."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "receptor_prepared.pdb"
            receptor = prepare_receptor(
                pdb_path=pdb_path,
                output_path=output_path,
                validate_chain="A",
                use_pdbfixer=False,  # Skip PDBFixer for unit test
            )

            assert receptor.has_chain("A")
            assert output_path.exists()

    def test_prepare_chain_not_found(self):
        """Fail if validated chain not found."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "receptor_prepared.pdb"

            with pytest.raises(
                ReceptorPreparationError, match="Chain Z not found"
            ):
                prepare_receptor(
                    pdb_path=pdb_path,
                    output_path=output_path,
                    validate_chain="Z",
                    use_pdbfixer=False,
                )

    def test_extract_single_chain_and_relabel(self):
        """A multi-chain structure is reduced to the chosen chain, relabeled A."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        source = ReceptorStructure(pdb_path)
        # fixture has chains A (2 residues) and B (1 residue)
        assert source.has_chain("A") and source.has_chain("B")

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "receptor_prepared.pdb"
            prepare_receptor(
                pdb_path=pdb_path,
                output_path=output_path,
                validate_chain="B",
                use_pdbfixer=False,
                extract_chain="B",
                relabel_chain="A",
            )

            prepared = ReceptorStructure(output_path)
            # Only one chain remains, labeled A, holding chain B's residues.
            assert list(prepared.chains.keys()) == ["A"]
            assert prepared.get_chain_length("A") == source.get_chain_length("B")
            # No temp single-chain file is left behind next to the output.
            assert not list(Path(tmpdir).glob(".*chain_*"))

    def test_extract_nonexistent_chain_errors(self):
        """Extracting a chain that is not present fails clearly."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "receptor_prepared.pdb"
            with pytest.raises(ReceptorPreparationError, match="Chain Z not found"):
                prepare_receptor(
                    pdb_path=pdb_path,
                    output_path=output_path,
                    use_pdbfixer=False,
                    extract_chain="Z",
                )


class TestReceptorPrepStage:
    """Tests for ReceptorPrepStage in DAG."""

    def test_stage_validate_missing_pdb(self, sample_job_spec, tmp_path):
        """Validation fails if PDB doesn't exist."""
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["receptor"]["source"] = "pdb"
        job_spec_dict["receptor"]["path"] = "/nonexistent/receptor.pdb"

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

        stage = ReceptorPrepStage()
        with pytest.raises(ValueError, match="not found"):
            stage.validate(ctx)

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips actual execution."""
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
            dry_run=True,  # Dry-run mode
        )

        stage = ReceptorPrepStage()
        stage.validate(ctx)  # Should pass
        stage.run(ctx)  # Should do nothing (dry-run)
        stage.verify(ctx)  # Should pass (dry-run doesn't verify)

        # No prepared PDB should be created
        assert not (ctx.output_dir / "receptor_prepared.pdb").exists()
