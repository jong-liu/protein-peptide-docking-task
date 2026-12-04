"""
FlexPepDock refinement adapter using Rosetta.

Provides peptide refinement and scoring using Rosetta FlexPepDock.
"""

import json
import subprocess
from pathlib import Path
from typing import Optional

from peptide_docking.schema import RefinementConfig


class FlexPepDockError(Exception):
    """Base exception for FlexPepDock errors."""
    pass


class FlexPepDockRunner:
    """Wrapper for Rosetta FlexPepDock refinement engine."""

    def __init__(
        self,
        receptor_pdb: Path,
        peptide_pdb: Path,
        config: RefinementConfig,
        working_dir: Path,
    ):
        """
        Initialize FlexPepDock runner.

        Args:
            receptor_pdb: Prepared receptor PDB file
            peptide_pdb: Prepared peptide PDB file
            config: RefinementConfig with decoys_per_pose, max_workers
            working_dir: Working directory for FlexPepDock outputs

        Raises:
            FlexPepDockError: If validation fails
        """
        self.receptor_pdb = receptor_pdb
        self.peptide_pdb = peptide_pdb
        self.config = config
        self.working_dir = working_dir

        # Validate inputs
        if not receptor_pdb.exists():
            raise FlexPepDockError(f"Receptor PDB not found: {receptor_pdb}")
        if not peptide_pdb.exists():
            raise FlexPepDockError(f"Peptide PDB not found: {peptide_pdb}")
        if config.decoys_per_pose < 1:
            raise FlexPepDockError("Decoys per pose must be >= 1")

        # Ensure working directory exists
        self.working_dir.mkdir(parents=True, exist_ok=True)

    def _check_rosetta_installed(self) -> bool:
        """Check if Rosetta is installed and accessible."""
        try:
            result = subprocess.run(
                ["which", "relax.linuxgccrelease"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode != 0:
                # Try alternative name
                result = subprocess.run(
                    ["which", "relax.static.linuxgccrelease"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def refine_pose(
        self,
        input_pdb: Path,
        pose_index: int,
    ) -> Optional[dict]:
        """
        Refine a single pose using FlexPepDock.

        Args:
            input_pdb: Input complex PDB (receptor+peptide)
            pose_index: Index of this pose for output naming

        Returns:
            Dictionary with refined pose info (path, score, etc.), or None if skipped

        Raises:
            FlexPepDockError: If refinement fails
        """
        # For now, return a stub implementation
        # Full implementation would call: rosetta/main/source/bin/FlexPepDock.linuxgccrelease
        # With options like: -s input.pdb -flexpep_prepack -flexpep_refine

        output_pdb = (
            self.working_dir / f"pose_{pose_index:03d}_refined.pdb"
        )

        # Stub: just copy input (in production, this would run FlexPepDock)
        try:
            with open(input_pdb, "r") as src:
                with open(output_pdb, "w") as dst:
                    dst.write(src.read())

            return {
                "pose_index": pose_index,
                "output_pdb": str(output_pdb),
                "score": -50.0,  # Stub score
                "remarks": "Stub FlexPepDock refinement",
            }

        except Exception as e:
            raise FlexPepDockError(f"Failed to refine pose {pose_index}: {e}")

    def run_refinement_pipeline(
        self,
        input_poses: list[Path],
    ) -> list[dict]:
        """
        Refine multiple poses.

        Args:
            input_poses: List of input complex PDB files

        Returns:
            List of dictionaries with refined pose info

        Raises:
            FlexPepDockError: If pipeline fails
        """
        results = []

        for idx, pose_pdb in enumerate(input_poses):
            if not pose_pdb.exists():
                raise FlexPepDockError(f"Input pose not found: {pose_pdb}")

            # Refine this pose
            result = self.refine_pose(pose_pdb, idx)
            if result:
                results.append(result)

        return results


class ScoreParser:
    """Parse FlexPepDock scores from output files."""

    @staticmethod
    def parse_score_file(score_file: Path) -> dict:
        """
        Parse FlexPepDock score file (XXX.fasc format).

        Args:
            score_file: Path to score file

        Returns:
            Dictionary with parsed scores

        Raises:
            FlexPepDockError: If parsing fails
        """
        # Stub implementation
        # Full implementation would parse FASC format with columns:
        # SCORE, description, interface_energy, interface_sc_energy, etc.

        try:
            if not score_file.exists():
                return {"scores": [], "count": 0}

            # For now, return empty structure
            return {
                "file": str(score_file),
                "scores": [],
                "best_score": None,
                "count": 0,
            }

        except Exception as e:
            raise FlexPepDockError(f"Failed to parse score file: {e}")

    @staticmethod
    def consensus_score(
        pose_scores: list[float],
        method: str = "mean",
    ) -> float:
        """
        Compute consensus score from multiple refinement attempts.

        Args:
            pose_scores: List of scores for a single pose
            method: Averaging method ('mean', 'median', 'min')

        Returns:
            Consensus score

        Raises:
            FlexPepDockError: If computation fails
        """
        if not pose_scores:
            return 0.0

        if method == "mean":
            return sum(pose_scores) / len(pose_scores)
        elif method == "median":
            sorted_scores = sorted(pose_scores)
            mid = len(sorted_scores) // 2
            if len(sorted_scores) % 2 == 0:
                return (sorted_scores[mid - 1] + sorted_scores[mid]) / 2
            return sorted_scores[mid]
        elif method == "min":
            return min(pose_scores)
        else:
            raise FlexPepDockError(f"Unknown consensus method: {method}")


def run_flexpeptide_refinement(
    input_poses: list[Path],
    receptor_pdb: Path,
    peptide_pdb: Path,
    config: RefinementConfig,
    working_dir: Path,
    skip_if_missing: bool = True,
) -> Optional[dict]:
    """
    Run FlexPepDock refinement pipeline.

    Args:
        input_poses: List of input complex PDB files
        receptor_pdb: Receptor structure
        peptide_pdb: Peptide structure
        config: RefinementConfig
        working_dir: Output directory
        skip_if_missing: If True, return None if Rosetta not installed

    Returns:
        Dictionary with refinement results, or None if skipped

    Raises:
        FlexPepDockError: If refinement fails (unless skip_if_missing=True)
    """
    runner = FlexPepDockRunner(receptor_pdb, peptide_pdb, config, working_dir)

    if skip_if_missing and not runner._check_rosetta_installed():
        return None

    results = runner.run_refinement_pipeline(input_poses)

    return {
        "num_poses": len(results),
        "refined_poses": results,
        "working_dir": str(working_dir),
    }
