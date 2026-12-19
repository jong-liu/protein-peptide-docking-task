"""
Unit tests for schema validation and contracts.
"""

import pytest
from pydantic import ValidationError

from peptide_docking.schema import (
    JobRequest,
    PeptideSpec,
    PeptideStructureMethod,
    ReceptorSpec,
    SourceType,
)


class TestReceptorSpec:
    """Tests for ReceptorSpec validation."""

    def test_valid_pdb_source(self):
        """Receptor from PDB file."""
        spec = ReceptorSpec(chain="A", source=SourceType.PDB, path="protein.pdb")
        assert spec.chain == "A"
        assert spec.source == SourceType.PDB
        assert spec.path == "protein.pdb"

    def test_valid_sequence_source(self):
        """Receptor from sequence."""
        spec = ReceptorSpec(chain="A", source=SourceType.SEQUENCE, sequence="MKVLLLSLLVT")
        assert spec.sequence == "MKVLLLSLLVT"

    def test_pdb_missing_path(self):
        """PDB source requires path."""
        with pytest.raises(ValidationError):
            ReceptorSpec(chain="A", source=SourceType.PDB)

    def test_sequence_missing_sequence(self):
        """SEQUENCE source requires sequence."""
        with pytest.raises(ValidationError):
            ReceptorSpec(chain="A", source=SourceType.SEQUENCE)


class TestPeptideSpec:
    """Tests for PeptideSpec validation."""

    def test_valid_sequence_source(self):
        """Peptide from sequence (most common)."""
        spec = PeptideSpec(chain="B", source=SourceType.SEQUENCE, sequence="RRWQWRMKKLG")
        assert spec.chain == "B"
        assert len(spec.sequence) == 11
        assert spec.conformer_count == 1

    def test_sequence_source_rejects_multiple_conformers(self):
        """The sequence builder currently supports exactly one extended conformer."""
        with pytest.raises(ValidationError):
            PeptideSpec(
                chain="B",
                source=SourceType.SEQUENCE,
                sequence="RRWQWRMKKLG",
                conformer_count=8,
            )

    def test_structure_method_defaults_to_auto(self):
        """A sequence peptide defaults to ESMFold-with-fallback."""
        spec = PeptideSpec(chain="B", source=SourceType.SEQUENCE, sequence="RRWQWRMKKLG")
        assert spec.structure_method == PeptideStructureMethod.AUTO

    def test_structure_method_accepts_each_choice(self):
        """All three structure methods parse from their string value."""
        for value in ("auto", "esmfold", "extended"):
            spec = PeptideSpec(chain="B", source=SourceType.SEQUENCE, sequence="RRWQWRMKKLG", structure_method=value)
            assert spec.structure_method.value == value

    def test_structure_method_rejects_unknown(self):
        """An unknown structure method is rejected at the schema boundary."""
        with pytest.raises(ValidationError):
            PeptideSpec(chain="B", source=SourceType.SEQUENCE, sequence="RRWQWRMKKLG", structure_method="colabfold")

    def test_valid_pdb_source(self):
        """Peptide from PDB file."""
        spec = PeptideSpec(chain="B", source=SourceType.PDB, path="peptide.pdb")
        assert spec.path == "peptide.pdb"

    def test_peptide_pdb_missing_path(self):
        """PDB source requires path."""
        with pytest.raises(ValidationError):
            PeptideSpec(chain="B", source=SourceType.PDB)


class TestJobRequest:
    """Tests for complete job specification."""

    def test_minimal_valid_job(self, sample_job_spec):
        """Minimal valid job with all defaults."""
        job = JobRequest(**sample_job_spec)
        assert job.job_id == "test-001"
        assert job.receptor.chain == "A"
        assert job.peptide.chain == "B"
        assert len(job.binding_site_residues) == 4
        assert job.docking.swarms == 100  # Default
        assert job.output.top_complexes == 9  # Default

    def test_job_without_binding_site(self, sample_job_spec_unrestricted):
        """Job spec without binding-site constraints (unrestricted docking)."""
        job = JobRequest(**sample_job_spec_unrestricted)
        assert job.binding_site_residues is None
        # Should still produce a valid job

    def test_job_with_custom_params(self):
        """Job with custom docking/clustering parameters."""
        spec = {
            "job_id": "custom-001",
            "receptor": {"chain": "A", "source": "pdb", "path": "receptor.pdb"},
            "peptide": {"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
            "docking": {"swarms": 200, "glowworms": 400, "steps": 500},
            "clustering": {"peptide_rmsd_cutoff_angstrom": 3.0},
        }
        job = JobRequest(**spec)
        assert job.docking.swarms == 200
        assert job.clustering.peptide_rmsd_cutoff_angstrom == 3.0

    def test_job_missing_required_field(self):
        """Missing job_id raises error."""
        with pytest.raises(ValidationError):
            JobRequest(
                receptor={"chain": "A", "source": "pdb", "path": "receptor.pdb"},
                peptide={"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
            )

    def test_job_invalid_top_complexes_range(self):
        """Top complexes must be in valid range [1, 99]."""
        with pytest.raises(ValidationError):
            JobRequest(
                job_id="bad-001",
                receptor={"chain": "A", "source": "pdb", "path": "receptor.pdb"},
                peptide={"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
                output={"top_complexes": 0},  # Invalid
            )

    def test_job_malformed(self, malformed_job_spec):
        """Malformed spec (missing path for PDB) raises error."""
        with pytest.raises(ValidationError):
            JobRequest(**malformed_job_spec)
