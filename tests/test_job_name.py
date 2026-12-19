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


class TestListJobsOrdering:
    """list_jobs orders by completion/activity time, most recent first."""

    def _mgr(self, tmp_path):
        return JobsManager(str(tmp_path / "jobs"), str(tmp_path / "results"))

    def test_completed_stamps_completed_at(self, tmp_path):
        mgr = self._mgr(tmp_path)
        job_id = mgr.create_job("u1", {"receptor": {}, "peptide": {}})
        assert "completed_at" not in mgr.get_job(job_id)
        mgr.update_job_status(job_id, "completed")
        assert mgr.get_job(job_id).get("completed_at")

    def test_most_recently_completed_first(self, tmp_path):
        mgr = self._mgr(tmp_path)
        first = mgr.create_job("u1", {"job_name": "first", "receptor": {}, "peptide": {}})
        second = mgr.create_job("u1", {"job_name": "second", "receptor": {}, "peptide": {}})

        # Complete them out of creation order: `first` finishes last, so it must
        # sort to the top even though its job id/creation came earlier.
        mgr.update_job_status(second, "completed")
        _stamp(mgr, second, "completed_at", "2026-01-01T00:00:00")
        mgr.update_job_status(first, "completed")
        _stamp(mgr, first, "completed_at", "2026-01-01T01:00:00")

        order = [j["job_id"] for j in mgr.list_jobs(user_id="u1")]
        assert order == [first, second]

    def test_pending_job_sorts_by_creation(self, tmp_path):
        mgr = self._mgr(tmp_path)
        older = mgr.create_job("u1", {"receptor": {}, "peptide": {}})
        _stamp(mgr, older, "created_at", "2026-01-01T00:00:00")
        newer = mgr.create_job("u1", {"receptor": {}, "peptide": {}})
        _stamp(mgr, newer, "created_at", "2026-01-02T00:00:00")

        order = [j["job_id"] for j in mgr.list_jobs(user_id="u1")]
        assert order == [newer, older]


def _stamp(mgr, job_id, field, value):
    """Overwrite a timestamp field on a stored job, for deterministic ordering."""
    import json

    path = mgr.jobs_dir / f"{job_id}.json"
    data = json.loads(path.read_text())
    data[field] = value
    path.write_text(json.dumps(data))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
