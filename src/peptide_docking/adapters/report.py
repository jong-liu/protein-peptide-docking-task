"""
Report generation utilities for final output.

Generates ranked poses CSV, PDB copies, and JSON summary.
"""

import csv
import json
import shutil
from pathlib import Path
from typing import Optional


class ReportGenerator:
    """Generate final docking results report."""

    def __init__(self, output_dir: Path):
        """
        Initialize report generator.

        Args:
            output_dir: Base output directory
        """
        self.output_dir = output_dir
        self.report_dir = output_dir / "report"
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def generate_ranked_poses_csv(
        self,
        pose_selections: list[dict],
        output_file: Optional[Path] = None,
    ) -> Path:
        """
        Generate CSV with ranked poses.

        Args:
            pose_selections: List of dicts with pose info
                Expected keys: rank, pdb_path, score, cluster_id (optional)
            output_file: Output CSV path (default: report/ranked_poses.csv)

        Returns:
            Path to generated CSV file
        """
        if output_file is None:
            output_file = self.report_dir / "ranked_poses.csv"

        with open(output_file, "w", newline="") as f:
            fieldnames = ["rank", "pdb_path", "score", "cluster_id", "file_size_kb"]
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for pose in pose_selections:
                # Compute file size
                pdb_path = Path(pose["pdb_path"])
                file_size_kb = pdb_path.stat().st_size / 1024 if pdb_path.exists() else 0

                row = {
                    "rank": pose.get("rank", "?"),
                    "pdb_path": pose.get("pdb_path", ""),
                    "score": pose.get("score", "?"),
                    "cluster_id": pose.get("cluster_id", ""),
                    "file_size_kb": f"{file_size_kb:.1f}",
                }
                writer.writerow(row)

        return output_file

    def copy_top_poses(
        self,
        pose_selections: list[dict],
        output_subdir: str = "poses",
    ) -> list[Path]:
        """
        Copy top poses to report directory.

        Args:
            pose_selections: List of dicts with 'rank' and 'pdb_path'
            output_subdir: Subdirectory for poses (default: "poses")

        Returns:
            List of paths to copied pose files
        """
        poses_dir = self.report_dir / output_subdir
        poses_dir.mkdir(parents=True, exist_ok=True)

        copied_files = []
        for pose in pose_selections:
            src_pdb = Path(pose["pdb_path"])
            if not src_pdb.exists():
                continue

            rank = pose.get("rank", "unknown")
            dst_pdb = poses_dir / f"top_{rank:02d}.pdb"

            shutil.copy2(src_pdb, dst_pdb)
            copied_files.append(dst_pdb)

        return copied_files

    def generate_summary_json(
        self,
        job_id: str,
        num_poses_total: int,
        num_poses_selected: int,
        num_clusters: int,
        output_file: Optional[Path] = None,
    ) -> Path:
        """
        Generate JSON summary report.

        Args:
            job_id: Job identifier
            num_poses_total: Total poses generated
            num_poses_selected: Top N selected
            num_clusters: Number of clusters
            output_file: Output JSON path (default: report/summary.json)

        Returns:
            Path to generated JSON file
        """
        if output_file is None:
            output_file = self.report_dir / "summary.json"

        summary = {
            "job_id": job_id,
            "num_poses_total": num_poses_total,
            "num_poses_selected": num_poses_selected,
            "num_clusters": num_clusters,
            "ranked_poses_csv": str(self.report_dir / "ranked_poses.csv"),
            "poses_directory": str(self.report_dir / "poses"),
        }

        with open(output_file, "w") as f:
            json.dump(summary, f, indent=2)

        return output_file

    def generate_full_report(
        self,
        job_id: str,
        pose_selections: list[dict],
        num_clusters: int = 0,
    ) -> dict:
        """
        Generate complete report (CSV, poses, summary).

        Args:
            job_id: Job identifier
            pose_selections: List of pose info dicts
            num_clusters: Number of clusters (optional)

        Returns:
            Dictionary with paths to all generated files
        """
        # Generate CSV
        csv_path = self.generate_ranked_poses_csv(pose_selections)

        # Copy poses
        pose_paths = self.copy_top_poses(pose_selections)

        # Generate summary
        summary_path = self.generate_summary_json(
            job_id=job_id,
            num_poses_total=len(pose_selections),
            num_poses_selected=len(pose_paths),
            num_clusters=num_clusters,
        )

        return {
            "ranked_poses_csv": str(csv_path),
            "poses_directory": str(self.report_dir / "poses"),
            "summary_json": str(summary_path),
            "num_poses_copied": len(pose_paths),
        }
