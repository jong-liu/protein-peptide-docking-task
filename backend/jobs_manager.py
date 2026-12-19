"""
Job management module for Protein-Peptide Docking Platform.

Handles:
- Job specification storage (jobs.json)
- Job status tracking
- Job history retrieval
"""

import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Stored uploads are named "<12-hex>_<original-stem>.pdb" (see backend/uploads.py).
# Strip that random prefix when deriving a display name from a receptor path.
_UPLOAD_PREFIX = re.compile(r"^[0-9a-f]{12}_")


def derive_job_name(job_spec: Dict) -> str:
    """Resolve a job's display name.

    Uses the caller-supplied ``job_name`` when present and non-blank; otherwise
    falls back to the receptor's identity — the PDB ID for a fetched structure,
    or the uploaded file's stem — so a job is never shown as a bare UUID.
    """
    supplied = (job_spec.get("job_name") or "").strip()
    if supplied:
        return supplied

    receptor = job_spec.get("receptor") or {}
    path = receptor.get("path")
    if path:
        stem = Path(path).name
        if stem.lower().endswith(".pdb"):
            stem = stem[:-4]
        stem = _UPLOAD_PREFIX.sub("", stem).strip()
        if stem:
            return stem.upper() if len(stem) == 4 else stem

    return job_spec.get("job_id", "")


def _write_json_atomic(path: Path, data: Dict) -> None:
    """Write JSON so readers never observe a partial file.

    Opening the target with "w" truncates it before the new bytes land, so a
    concurrent reader could see an empty file and fail with
    "Expecting value: line 1 column 1". Jobs are updated from the pipeline's
    background thread while clients poll, so that window was reachable in
    practice. Writing a sibling temp file and renaming it is atomic on POSIX.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class JobsManager:
    """Manages job specifications and status."""

    def __init__(self, jobs_dir: str, results_dir: str):
        self.jobs_dir = Path(jobs_dir)
        self.results_dir = Path(results_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.results_dir.mkdir(parents=True, exist_ok=True)

    def create_job(self, user_id: str, job_spec: Dict) -> str:
        """
        Create and store a new job specification.

        Returns:
            job_id (str): Unique job identifier
        """
        job_id = str(uuid.uuid4())[:12]  # Short UUID

        # Stamp the generated id into the spec itself: the pipeline builds a
        # JobRequest from this dict, and JobRequest requires job_id. Without
        # this, every submitted job failed validation immediately.
        job_spec = {**job_spec, "job_id": job_id}

        # Resolve the display name now (receptor ID fallback when blank) and keep
        # it both top-level, for cheap listing, and inside the validated spec.
        job_name = derive_job_name(job_spec)
        job_spec["job_name"] = job_name

        job_data = {
            "job_id": job_id,
            "job_name": job_name,
            "user_id": user_id,
            "created_at": datetime.utcnow().isoformat(),
            "status": "pending",
            "spec": job_spec,
            "log_url": f"/api/logs/{job_id}",
            "result_url": None,
        }

        _write_json_atomic(self.jobs_dir / f"{job_id}.json", job_data)

        return job_id

    def get_job(self, job_id: str) -> Optional[Dict]:
        """Retrieve job metadata."""
        job_path = self.jobs_dir / f"{job_id}.json"
        if not job_path.exists():
            return None

        with open(job_path, "r") as f:
            return json.load(f)

    @staticmethod
    def _activity_ts(job: Dict) -> str:
        """Timestamp a job is sorted by: when it finished, else last activity.

        Completed jobs carry ``completed_at`` (stamped on completion), so the
        most recently finished result rises to the top. In-flight, failed or
        legacy jobs fall back to ``updated_at`` then ``created_at`` so they
        still interleave by their latest activity rather than by job id.
        """
        return job.get("completed_at") or job.get("updated_at") or job.get("created_at") or ""

    def list_jobs(self, user_id: str = None, limit: int = 50) -> List[Dict]:
        """
        List jobs (all if admin, only user's if regular user).

        Ordered by completion/activity time, most recent first, so the job
        history reflects the order results came in rather than job id order.

        Args:
            user_id: Filter by user (None = all)
            limit: Maximum results

        Returns:
            List of job metadata dicts
        """
        jobs = []
        for job_file in self.jobs_dir.glob("*.json"):
            try:
                with open(job_file, "r") as f:
                    job_data = json.load(f)
            except (json.JSONDecodeError, OSError):
                # Skip an unreadable job rather than failing the whole listing.
                continue
            if user_id is None or job_data.get("user_id") == user_id:
                jobs.append(job_data)
        # Sort after filtering so the limit keeps the newest matching jobs, not
        # whichever happened to sort first by filename.
        jobs.sort(key=self._activity_ts, reverse=True)
        return jobs[:limit]

    def update_job_status(
        self, job_id: str, status: str, result_url: str = None, error: str = None
    ) -> bool:
        """
        Update job status (pending → running → completed/failed).

        Args:
            job_id: Job identifier
            status: One of [pending, running, completed, failed]
            result_url: URL to result manifest if completed
            error: Error message if failed
        """
        job = self.get_job(job_id)
        if not job:
            return False

        job["status"] = status
        job["updated_at"] = datetime.utcnow().isoformat()
        # Stamp the completion time once, so the job history can be ordered by
        # when results actually came in (see list_jobs / _activity_ts).
        if status == "completed" and not job.get("completed_at"):
            job["completed_at"] = job["updated_at"]
        if result_url:
            job["result_url"] = result_url
        if error:
            job["error"] = error

        _write_json_atomic(self.jobs_dir / f"{job_id}.json", job)

        return True

    def update_job_progress(
        self,
        job_id: str,
        current_stage: str,
        current_index: int,
        total_stages: int,
        stages: List[str],
        completed: int,
    ) -> bool:
        """
        Record live pipeline progress on the job so clients can poll it.

        Args:
            current_stage: Name of the stage now running (or last settled).
            current_index: 0-based index of ``current_stage`` in the pipeline.
            total_stages: Number of stages in the pipeline.
            stages: Ordered stage names (sent once so the UI can list them).
            completed: Number of stages that have finished.
        """
        job = self.get_job(job_id)
        if not job:
            return False

        job["progress"] = {
            "current_stage": current_stage,
            "current_index": current_index,
            "completed": completed,
            "total": total_stages,
            "stages": stages,
            "updated_at": datetime.utcnow().isoformat(),
        }
        job["updated_at"] = datetime.utcnow().isoformat()
        _write_json_atomic(self.jobs_dir / f"{job_id}.json", job)
        return True

    def delete_job(self, job_id: str) -> bool:
        """
        Delete a job: its spec JSON, its working directory and its results.

        Returns True if the job spec existed and was removed. Result/work
        directories are removed best-effort (ignored if absent).
        """
        job_path = self.jobs_dir / f"{job_id}.json"
        existed = job_path.exists()
        if existed:
            job_path.unlink()

        # Working dir lives at jobs_dir/<job_id>/, results at results_dir/<job_id>/.
        for path in (self.jobs_dir / job_id, self.results_dir / job_id):
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)

        return existed

    def get_result_manifest(self, job_id: str) -> Optional[Dict]:
        """Retrieve result manifest (if job completed)."""
        manifest_path = self.results_dir / job_id / "manifest.json"
        if not manifest_path.exists():
            return None

        with open(manifest_path, "r") as f:
            return json.load(f)

    def list_result_files(self, job_id: str) -> Dict[str, List[str]]:
        """
        List all result files for a completed job.

        Returns:
            {
                "csv": ["ranked_poses.csv"],
                "pdb": ["top_1.pdb", "top_2.pdb", ...],
                "json": ["summary.json", "manifest.json"]
            }
        """
        result_root = self.results_dir / job_id
        if not result_root.exists():
            return {}

        files = {"csv": [], "pdb": [], "json": [], "other": []}
        for file_path in result_root.rglob("*"):
            if file_path.is_file():
                suffix = file_path.suffix.lower()
                if suffix == ".csv":
                    files["csv"].append(file_path.name)
                elif suffix == ".pdb":
                    files["pdb"].append(file_path.name)
                elif suffix == ".json":
                    files["json"].append(file_path.name)
                else:
                    files["other"].append(file_path.name)

        return {k: sorted(v) for k, v in files.items() if v}
