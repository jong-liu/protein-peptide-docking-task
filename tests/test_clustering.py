"""
Unit tests for RMSD clustering and Top-9 selection.
"""

import json
import tempfile
from pathlib import Path

import numpy as np
import pytest

from peptide_docking.adapters.clustering import (
    ClusteringEngine,
    PoseInfo,
    RMSDCalculator,
    Top9Selector,
    run_clustering_pipeline,
)
from peptide_docking.dag import ExecutionContext, RMSDClusteringStage, Top9SelectionStage
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest


class TestRMSDCalculator:
    """Tests for RMSD calculation."""

    def test_compute_pairwise_rmsd_single_pose(self, tmp_path):
        """Handle single pose (no comparison needed)."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        calc = RMSDCalculator()
        rmsd_matrix = calc.compute_pairwise_rmsd([receptor_pdb])

        assert rmsd_matrix.shape == (1, 1)
        assert rmsd_matrix[0, 0] == 0.0

    def test_compute_pairwise_rmsd_two_poses(self):
        """Compute RMSD between two poses."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_pdb = Path(__file__).parent / "fixtures" / "test_peptide.pdb"

        calc = RMSDCalculator()
        rmsd_matrix = calc.compute_pairwise_rmsd([receptor_pdb, peptide_pdb])

        assert rmsd_matrix.shape == (2, 2)
        assert rmsd_matrix[0, 0] == 0.0
        assert rmsd_matrix[1, 1] == 0.0
        # RMSD should be symmetric
        assert rmsd_matrix[0, 1] == rmsd_matrix[1, 0]

    def test_get_ca_coords_success(self):
        """Extract CA coordinates from PDB."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        calc = RMSDCalculator()

        coords = calc._get_ca_coords(receptor_pdb, chain_id="A")
        # test_receptor.pdb has chain A with 2 residues
        assert coords is not None
        assert coords.shape[0] >= 1  # At least one CA

    def test_get_ca_coords_missing_chain(self):
        """Handle missing chain gracefully."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        calc = RMSDCalculator()

        coords = calc._get_ca_coords(receptor_pdb, chain_id="Z")
        assert coords is None


class TestClusteringEngine:
    """Tests for hierarchical clustering."""

    def test_cluster_by_rmsd_single_pose(self):
        """Single pose gets cluster 1."""
        rmsd_matrix = np.array([[0.0]])
        engine = ClusteringEngine()
        clusters = engine.cluster_by_rmsd(rmsd_matrix, cutoff_angstrom=2.0)

        assert len(clusters) == 1
        assert clusters[0] == 1

    def test_cluster_by_rmsd_two_similar_poses(self):
        """Two similar poses in same cluster."""
        rmsd_matrix = np.array([[0.0, 1.0], [1.0, 0.0]])
        engine = ClusteringEngine()
        clusters = engine.cluster_by_rmsd(rmsd_matrix, cutoff_angstrom=2.0)

        # Both should be in same cluster (RMSD=1 < cutoff=2)
        assert len(clusters) == 2
        assert clusters[0] == clusters[1]

    def test_cluster_by_rmsd_two_distant_poses(self):
        """Two distant poses in different clusters."""
        rmsd_matrix = np.array([[0.0, 5.0], [5.0, 0.0]])
        engine = ClusteringEngine()
        clusters = engine.cluster_by_rmsd(rmsd_matrix, cutoff_angstrom=2.0)

        # Should be in different clusters (RMSD=5 > cutoff=2)
        assert len(clusters) == 2
        assert clusters[0] != clusters[1]

    def test_get_cluster_stats(self):
        """Compute cluster statistics."""
        pose_infos = [
            PoseInfo(pose_id=0, pdb_path=Path("p0.pdb"), score=-50.0, cluster_id=1),
            PoseInfo(pose_id=1, pdb_path=Path("p1.pdb"), score=-48.0, cluster_id=1),
            PoseInfo(pose_id=2, pdb_path=Path("p2.pdb"), score=-40.0, cluster_id=2),
        ]
        cluster_ids = np.array([1, 1, 2])

        engine = ClusteringEngine()
        stats = engine.get_cluster_stats(pose_infos, cluster_ids)

        assert len(stats) == 2
        assert stats[1]["num_poses"] == 2
        assert stats[1]["best_score"] == -50.0
        assert stats[2]["num_poses"] == 1


class TestTop9Selector:
    """Tests for Top-9 selection."""

    def test_select_top_n_diverse_single_pose(self):
        """Single pose trivially selected."""
        pose_infos = [PoseInfo(pose_id=0, pdb_path=Path("p0.pdb"), score=-50.0)]
        cluster_ids = np.array([1])
        rmsd_matrix = np.array([[0.0]])

        selector = Top9Selector()
        selected = selector.select_top_n_diverse(pose_infos, cluster_ids, rmsd_matrix, top_n=1)

        assert len(selected) == 1
        assert selected[0].pose_id == 0

    def test_select_top_n_respects_limit(self):
        """Selection respects top_n limit."""
        pose_infos = [
            PoseInfo(pose_id=i, pdb_path=Path(f"p{i}.pdb"), score=-50.0 + i, cluster_id=i)
            for i in range(10)
        ]
        cluster_ids = np.array(list(range(10)))
        rmsd_matrix = np.eye(10)  # Orthogonal (all different)

        selector = Top9Selector()
        selected = selector.select_top_n_diverse(pose_infos, cluster_ids, rmsd_matrix, top_n=5)

        assert len(selected) == 5


class TestRMSDClusteringStage:
    """Tests for RMSDClusteringStage."""

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips clustering."""
        import shutil

        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        # Setup output directory
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        filtered_dir = output_dir / "filtered_poses"
        filtered_dir.mkdir(parents=True)

        # Create dummy filtered poses
        for i in range(3):
            pose_file = filtered_dir / f"pose_{i:03d}.pdb"
            shutil.copy(receptor_pdb, pose_file)

        job_spec_dict = sample_job_spec.copy()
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
            output_dir=output_dir,
            manifest=manifest,
            dry_run=True,
        )

        stage = RMSDClusteringStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)


class TestTop9SelectionStage:
    """Tests for Top9SelectionStage."""

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips selection."""
        import shutil

        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"

        # Setup output directory
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        filtered_dir = output_dir / "filtered_poses"
        filtered_dir.mkdir(parents=True)

        # Create dummy poses
        for i in range(5):
            pose_file = filtered_dir / f"pose_{i:03d}.pdb"
            shutil.copy(receptor_pdb, pose_file)

        job_spec_dict = sample_job_spec.copy()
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
            output_dir=output_dir,
            manifest=manifest,
            dry_run=True,
        )

        stage = Top9SelectionStage()
        stage.validate(ctx)
        stage.run(ctx)
        stage.verify(ctx)


class TestClusteringPipeline:
    """Integration tests for clustering pipeline."""

    def test_run_clustering_pipeline_empty(self):
        """Handle empty pose list."""
        result = run_clustering_pipeline([], [])
        assert "error" in result

    def test_run_clustering_pipeline_single_pose(self):
        """Single pose trivially clusters."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        result = run_clustering_pipeline(
            [receptor_pdb],
            [-50.0],
            rmsd_cutoff=2.0,
            top_n=1,
        )

        assert result["num_poses"] == 1
        assert result["num_clusters"] == 1
