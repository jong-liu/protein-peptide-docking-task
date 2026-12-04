"""
Pytest configuration and shared fixtures.
"""

import json
from pathlib import Path

import pytest


@pytest.fixture
def sample_job_spec():
    """Minimal valid job specification."""
    return {
        "job_id": "test-001",
        "receptor": {"chain": "A", "source": "pdb", "path": "receptor.pdb"},
        "peptide": {"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
        "binding_site_residues": ["A:152", "A:156", "A:160", "A:161"],
    }


@pytest.fixture
def sample_job_spec_unrestricted():
    """Job spec without binding-site constraints (unrestricted docking)."""
    return {
        "job_id": "test-002",
        "receptor": {"chain": "A", "source": "pdb", "path": "receptor.pdb"},
        "peptide": {"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
        "binding_site_residues": None,
    }


@pytest.fixture
def malformed_job_spec():
    """Job spec with schema violations."""
    return {
        "job_id": "test-bad",
        "receptor": {"chain": "A", "source": "pdb"},  # Missing path
        "peptide": {"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
    }


@pytest.fixture
def examples_dir():
    """Path to examples directory."""
    return Path(__file__).parent.parent / "examples"


@pytest.fixture
def tmp_job_spec(tmp_path, sample_job_spec):
    """Write sample job spec to temporary file and return path."""
    job_file = tmp_path / "job.json"
    with open(job_file, "w") as f:
        json.dump(sample_job_spec, f)
    return job_file
