"""
LightDock docking engine adapter.

Provides subprocess orchestration for LightDock docking runs.
"""

import json
import subprocess
from pathlib import Path
from typing import Optional

from peptide_docking.schema import DockingConfig


class LightDockError(Exception):
    """Base exception for LightDock errors."""
    pass


class LightDockRunner:
    """Wrapper for LightDock docking engine."""

    def __init__(
        self,
        receptor_pdb: Path,
        peptide_pdb: Path,
        config: DockingConfig,
        working_dir: Path,
    ):
        """
        Initialize LightDock runner.

        Args:
            receptor_pdb: Prepared receptor PDB file
            peptide_pdb: Prepared peptide PDB file
            config: DockingConfig with swarms, glowworms, steps
            working_dir: Working directory for LightDock outputs

        Raises:
            LightDockError: If validation fails
        """
        self.receptor_pdb = receptor_pdb
        self.peptide_pdb = peptide_pdb
        self.config = config
        self.working_dir = working_dir

        # Validate inputs
        if not receptor_pdb.exists():
            raise LightDockError(f"Receptor PDB not found: {receptor_pdb}")
        if not peptide_pdb.exists():
            raise LightDockError(f"Peptide PDB not found: {peptide_pdb}")
        if config.swarms < 1 or config.glowworms < 1 or config.steps < 1:
            raise LightDockError("Docking parameters must be positive integers")

        # Ensure working directory exists
        self.working_dir.mkdir(parents=True, exist_ok=True)

    def _check_lightdock_installed(self) -> bool:
        """Check if LightDock is installed and accessible."""
        try:
            result = subprocess.run(
                ["lightdock", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def setup(self) -> None:
        """
        Set up LightDock simulation.

        Runs: lightdock setup
        Creates: setup.json, lightdock.conf, restart directory

        Raises:
            LightDockError: If setup fails
        """
        setup_cmd = [
            "lightdock",
            "setup",
            str(self.receptor_pdb),
            str(self.peptide_pdb),
            str(self.config.swarms),
            str(self.config.glowworms),
            "-s",
            "20",  # Random seed for reproducibility (could be configurable)
            "-c",
            str(self.config.max_workers),
        ]

        try:
            result = subprocess.run(
                setup_cmd,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=120,
            )

            if result.returncode != 0:
                raise LightDockError(
                    f"LightDock setup failed: {result.stderr or result.stdout}"
                )

        except subprocess.TimeoutExpired:
            raise LightDockError("LightDock setup timed out")
        except FileNotFoundError:
            raise LightDockError(
                "LightDock not installed. Install with: pip install lightdock"
            )

    def run(self) -> None:
        """
        Run LightDock docking simulation.

        Runs: lightdock run
        Requires: setup.json from setup() phase
        Creates: gso_*.out files with poses

        Raises:
            LightDockError: If run fails
        """
        setup_file = self.working_dir / "setup.json"
        if not setup_file.exists():
            raise LightDockError("LightDock setup.json not found. Run setup() first.")

        run_cmd = [
            "lightdock",
            "run",
            str(setup_file),
            str(self.config.steps),
            "-c",
            str(self.config.max_workers),
        ]

        try:
            result = subprocess.run(
                run_cmd,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=3600,  # 1 hour timeout
            )

            if result.returncode != 0:
                raise LightDockError(
                    f"LightDock run failed: {result.stderr or result.stdout}"
                )

        except subprocess.TimeoutExpired:
            raise LightDockError("LightDock run timed out")

    def analyze(self) -> dict:
        """
        Analyze LightDock results.

        Runs: lightdock analyze
        Creates: ranked and sorted poses

        Returns:
            Dictionary with ranking info and pose files

        Raises:
            LightDockError: If analysis fails
        """
        # Find the last glowworm output file
        gso_files = sorted(self.working_dir.glob("gso_*.out"))
        if not gso_files:
            raise LightDockError("No LightDock GSO output files found")

        last_gso = gso_files[-1]  # Last iteration

        analyze_cmd = [
            "lightdock",
            "analyze",
            str(last_gso),
            "-cut",
            "10",  # Analyze top 10 poses
        ]

        try:
            result = subprocess.run(
                analyze_cmd,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=120,
            )

            if result.returncode != 0:
                raise LightDockError(
                    f"LightDock analyze failed: {result.stderr or result.stdout}"
                )

            # Look for generated PDB files
            pdb_files = sorted(self.working_dir.glob("lightdock_*.pdb"))

            return {
                "num_poses": len(pdb_files),
                "pose_files": [str(f) for f in pdb_files],
                "last_gso": str(last_gso),
            }

        except subprocess.TimeoutExpired:
            raise LightDockError("LightDock analyze timed out")

    def run_full_pipeline(self) -> dict:
        """
        Run complete LightDock pipeline: setup → run → analyze.

        Returns:
            Dictionary with results (pose files, counts, etc.)

        Raises:
            LightDockError: If any step fails
        """
        self.setup()
        self.run()
        results = self.analyze()
        return results


def run_lightdock_docking(
    receptor_pdb: Path,
    peptide_pdb: Path,
    config: DockingConfig,
    working_dir: Path,
    skip_if_missing: bool = True,
) -> Optional[dict]:
    """
    Run LightDock docking.

    Args:
        receptor_pdb: Prepared receptor PDB
        peptide_pdb: Prepared peptide PDB
        config: DockingConfig with swarms, glowworms, steps
        working_dir: Output directory
        skip_if_missing: If True, return None if LightDock not installed instead of raising

    Returns:
        Dictionary with pose files and results, or None if skipped

    Raises:
        LightDockError: If docking fails (unless skip_if_missing=True)
    """
    runner = LightDockRunner(receptor_pdb, peptide_pdb, config, working_dir)

    if skip_if_missing and not runner._check_lightdock_installed():
        return None

    return runner.run_full_pipeline()
