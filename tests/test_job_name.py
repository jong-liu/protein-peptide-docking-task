"""Tests for job-name resolution (explicit name, receptor-ID fallback)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from jobs_manager import JobsManager, derive_job_name  # noqa: E402


class TestDeriveJobName:
    """derive_job_name picks the explicit name, else the receptor identity."""

    def test_explicit_name_wins(self):
        spec = {"job_name": "My run", "receptor": {"path": "x/ab12cd34ef56_1hpv.pdb"}}
        assert derive_job_name(spec) == "My run"

    def test_blank_name_falls_back_to_receptor(self):
        spec = {"job_name": "   ", "receptor": {"path": "x/ab12cd34ef56_1hpv.pdb"}}
        assert derive_job_name(spec) == "1HPV"

    def test_missing_name_falls_back_to_receptor(self):
        spec = {"receptor": {"path": "uploads/u1/ab12cd34ef56_5mio.pdb"}}
        assert derive_job_name(spec) == "5MIO"

    def test_upload_stem_kept_when_not_a_pdb_id(self):
        spec = {"receptor": {"path": "uploads/u1/ab12cd34ef56_my_protein.pdb"}}
        assert derive_job_name(spec) == "my_protein"

    def test_prefix_stripped_only_when_present(self):
        spec = {"receptor": {"path": "demo/sample-receptor.pdb"}}
        assert derive_job_name(spec) == "sample-receptor"

    def test_no_receptor_path_falls_back_to_job_id(self):
        spec = {"job_id": "abc123", "receptor": {"source": "sequence"}}
        assert derive_job_name(spec) == "abc123"


class TestCreateJobStoresName:
    """create_job persists the resolved name, top-level and inside the spec."""

    def _mgr(self, tmp_path):
        return JobsManager(str(tmp_path / "jobs"), str(tmp_path / "results"))

    def test_explicit_name_stored(self, tmp_path):
        mgr = self._mgr(tmp_path)
        job_id = mgr.create_job(
            "u1", {"job_name": "Trial A", "receptor": {"path": "x/aaaaaaaaaaaa_1abc.pdb"}, "peptide": {}}
        )
        job = mgr.get_job(job_id)
        assert job["job_name"] == "Trial A"
        assert job["spec"]["job_name"] == "Trial A"

    def test_blank_name_defaults_to_receptor_id(self, tmp_path):
        mgr = self._mgr(tmp_path)
        job_id = mgr.create_job(
            "u1", {"receptor": {"path": "x/aaaaaaaaaaaa_1abc.pdb"}, "peptide": {}}
        )
        job = mgr.get_job(job_id)
        assert job["job_name"] == "1ABC"

    def test_name_appears_in_listing(self, tmp_path):
        mgr = self._mgr(tmp_path)
        mgr.create_job("u1", {"job_name": "Listed", "receptor": {}, "peptide": {}})
        jobs = mgr.list_jobs(user_id="u1")
        assert len(jobs) == 1
        assert jobs[0]["job_name"] == "Listed"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
