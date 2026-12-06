"""
Pipeline runner for Protein-Peptide Docking Platform.

Integrates with the docking DAG and handles job execution.
Supports subprocess, SLURM, and GitHub Actions modes.
"""

import json
import logging
import os
import queue
import subprocess
import threading
from pathlib import Path
from typing import Dict, Optional

from peptide_docking.dag import build_default_dag, ExecutionContext
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest


logger = logging.getLogger(__name__)


class PipelineRunner:
    """Runs docking jobs using the peptide_docking DAG."""

    def __init__(
        self,
        jobs_dir: str,
        results_dir: str,
        job_callback=None,
        progress_callback=None,
        max_concurrent: Optional[int] = None,
    ):
        """
        Initialize runner.

        Args:
            jobs_dir: Directory containing job spec JSONs
            results_dir: Directory for output results
            job_callback: Callback function(job_id, status, error) for status updates
            progress_callback: Optional callback(job_id, current_stage, index,
                total, stages, completed) fired as each pipeline stage starts
                and finishes, so the API can persist live progress.
            max_concurrent: Max docking jobs running at once. Defaults to the
                MAX_CONCURRENT_JOBS env var, else 2. Each job drives CPU-heavy
                LightDock + PyRosetta subprocesses, so a batch submission must be
                bounded rather than spawning one thread per job.
        """
        self.jobs_dir = Path(jobs_dir)
        self.results_dir = Path(results_dir)
        self.job_callback = job_callback
        self.progress_callback = progress_callback
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.results_dir.mkdir(parents=True, exist_ok=True)

        if max_concurrent is None:
            max_concurrent = int(os.environ.get("MAX_CONCURRENT_JOBS", "2"))
        self.max_concurrent = max(1, max_concurrent)

        # Background jobs are queued and drained by a fixed pool of workers, so
        # submitting 50 peptides enqueues 50 jobs that run `max_concurrent` at a
        # time (the rest stay "pending") instead of starting 50 threads at once.
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._workers_started = False
        self._workers_lock = threading.Lock()

    def _ensure_workers(self) -> None:
        """Start the worker pool once, lazily, on first background submission."""
        with self._workers_lock:
            if self._workers_started:
                return
            for i in range(self.max_concurrent):
                t = threading.Thread(
                    target=self._worker_loop,
                    name=f"docking-worker-{i}",
                    daemon=True,
                )
                t.start()
            self._workers_started = True
            logger.info(f"Started {self.max_concurrent} docking worker(s)")

    def _worker_loop(self) -> None:
        """Pull queued job IDs and run them one at a time per worker."""
        while True:
            job_id = self._queue.get()
            try:
                self._run_job_internal(job_id)
            except Exception as e:  # pragma: no cover - defensive
                logger.error(f"Worker crashed on job {job_id}: {e}", exc_info=True)
            finally:
                self._queue.task_done()

    def run_job(self, job_id: str, background: bool = True) -> bool:
        """
        Execute a docking job.

        Args:
            job_id: Job identifier
            background: Queue for a background worker if True; run inline if False

        Returns:
            True if started/queued successfully, False otherwise
        """
        job_path = self.jobs_dir / f"{job_id}.json"
        if not job_path.exists():
            logger.error(f"Job not found: {job_id}")
            return False

        if background:
            self._ensure_workers()
            self._queue.put(job_id)
            return True
        else:
            return self._run_job_internal(job_id)

    def _run_job_internal(self, job_id: str) -> bool:
        """Internal job execution logic."""
        try:
            # Load job spec
            job_path = self.jobs_dir / f"{job_id}.json"
            with open(job_path, "r") as f:
                job_data = json.load(f)

            job_spec = job_data.get("spec")
            if not job_spec:
                raise ValueError("Job spec missing")

            # Notify: running
            if self.job_callback:
                self.job_callback(job_id, "running", None)

            logger.info(f"Starting job {job_id}: {job_spec}")

            # Create JobRequest and ExecutionContext
            job_request = JobRequest(**job_spec)

            working_dir = self.jobs_dir / job_id / "work"
            output_dir = self.results_dir / job_id
            working_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)

            manifest = ManifestRecord(
                job_id=job_id,
                created_at=__import__("datetime").datetime.utcnow(),
                input_hash="computed_on_first_run",
                git_commit="N/A",
                output_directory=str(output_dir),
            )

            ctx = ExecutionContext(
                job_spec=job_request,
                working_dir=working_dir,
                output_dir=output_dir,
                manifest=manifest,
                dry_run=False,
            )

            # Build and run DAG
            dag = build_default_dag()

            stage_names = dag.stage_names()

            def _on_stage(stage_name, index, total, status):
                """Persist live progress; a settled stage bumps the done count."""
                if not self.progress_callback:
                    return
                completed = index + 1 if status in ("completed", "failed") else index
                try:
                    self.progress_callback(
                        job_id, stage_name, index, total, stage_names, completed
                    )
                except Exception:  # pragma: no cover - progress is best-effort
                    logger.warning("progress callback failed for %s", job_id, exc_info=True)

            dag.run(ctx, on_stage=_on_stage)

            # Save manifest
            manifest_path = output_dir / "manifest.json"
            ctx.manifest.save(manifest_path)

            # Notify: completed
            logger.info(f"Job {job_id} completed successfully")
            if self.job_callback:
                self.job_callback(
                    job_id,
                    "completed",
                    None,
                    result_url=f"/api/results/{job_id}",
                )

            return True

        except Exception as e:
            logger.error(f"Job {job_id} failed: {str(e)}", exc_info=True)
            if self.job_callback:
                self.job_callback(job_id, "failed", str(e))
            return False

    def run_job_slurm(self, job_id: str, slurm_script: str) -> str:
        """
        Submit job to SLURM cluster (optional).

        Args:
            job_id: Job identifier
            slurm_script: Path to SLURM batch script

        Returns:
            SLURM job ID if successful, empty string otherwise
        """
        try:
            result = subprocess.run(
                ["sbatch", "--job-name", f"docking-{job_id}", slurm_script],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                # Extract SLURM job ID from output: "Submitted batch job 12345"
                slurm_id = result.stdout.strip().split()[-1]
                logger.info(f"Job {job_id} submitted to SLURM: {slurm_id}")
                return slurm_id
            else:
                logger.error(f"SLURM submission failed: {result.stderr}")
                return ""
        except Exception as e:
            logger.error(f"SLURM submission error: {e}")
            return ""

    def run_job_github_actions(self, job_id: str) -> bool:
        """
        Trigger GitHub Actions workflow by pushing job spec.

        Args:
            job_id: Job identifier

        Returns:
            True if triggered successfully
        """
        try:
            # This would be called by a GitHub Actions workflow
            # that monitors the jobs/ directory for new JSON files
            logger.info(f"Job {job_id} ready for GitHub Actions pickup")
            return True
        except Exception as e:
            logger.error(f"GitHub Actions trigger error: {e}")
            return False
