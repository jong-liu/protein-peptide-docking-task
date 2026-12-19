"""
RMSD clustering and Top-9 selection utilities.

Provides hierarchical clustering of protein-peptide poses by RMSD,
and deterministic selection of diverse representatives.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from Bio import PDB
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform


@dataclass
class PoseInfo:
    """Metadata for a single pose."""

    pose_id: int
    pdb_path: Path
    score: float
    cluster_id: Optional[int] = None
    rmsd_to_seed: Optional[float] = None


class RMSDCalculator:
    """Compute all-pairs RMSD for pose comparison."""

    # The peptide is always chain B in the normalized complexes this pipeline
    # produces (lightdock.PEPTIDE_CHAIN_ID / pdb_utils.normalize_complex relabel
    # it to B regardless of the input chain). Clustering compares *peptide* CA
    # positions in the shared receptor frame, so the default must be B. It was
    # "P" before, which matched nothing: every pose fell through to the dummy
    # fallback below, every pairwise RMSD came out 0, and all poses collapsed
    # into a single cluster.
    PEPTIDE_CHAIN_ID = "B"

    @staticmethod
    def _get_ca_coords(pdb_path: Path, chain_id: str = PEPTIDE_CHAIN_ID) -> Optional[np.ndarray]:
        """
        Extract CA coordinates from a PDB file.

        Args:
            pdb_path: Path to PDB file
            chain_id: Chain identifier (default "B", the peptide chain)

        Returns:
            Array of shape (N, 3) with CA coordinates, or None if extraction fails
        """
        try:
            parser = PDB.PDBParser(QUIET=True)
            structure = parser.get_structure("pose", str(pdb_path))

            coords = []
            for model in structure:
                for chain in model:
                    if chain.id == chain_id:
                        for residue in chain:
                            if "CA" in residue:
                                coords.append(residue["CA"].coord)

            if not coords:
                return None

            return np.array(coords)

        except Exception as e:
            print(f"Warning: Failed to extract coords from {pdb_path}: {e}")
            return None

    @staticmethod
    def _compute_rmsd(coords1: np.ndarray, coords2: np.ndarray) -> float:
        """
        Compute RMSD between two sets of coordinates.

        Args:
            coords1: Array of shape (N, 3)
            coords2: Array of shape (N, 3)

        Returns:
            RMSD value in Angstroms
        """
        if len(coords1) != len(coords2):
            return float("inf")

        diff = coords1 - coords2
        return float(np.sqrt(np.mean(np.sum(diff**2, axis=1))))

    # Distance assigned between a pose whose peptide chain could not be read and
    # any other pose. Deliberately large so such a pose is pushed into its own
    # cluster instead of silently merging. Finite (not inf) so scipy linkage can
    # still run. A pose landing here signals a real problem -- see the warning in
    # compute_pairwise_rmsd and RMSDClusteringStage.
    _UNREADABLE_DISTANCE = 1.0e6

    def compute_pairwise_rmsd(self, pose_paths: list[Path], peptide_chain: str = PEPTIDE_CHAIN_ID) -> np.ndarray:
        """
        Compute all-pairs peptide-CA RMSD matrix.

        Poses share the receptor frame, so this is a direct (un-superposed) RMSD
        of peptide CA atoms -- the quantity that distinguishes binding modes.

        Args:
            pose_paths: List of PDB file paths
            peptide_chain: Chain id of the peptide (default "B")

        Returns:
            Square RMSD distance matrix of shape (N, N)
        """
        n = len(pose_paths)
        rmsd_matrix = np.zeros((n, n))

        all_coords = []
        self.unreadable_poses: list[Path] = []
        for pdb_path in pose_paths:
            coords = self._get_ca_coords(pdb_path, chain_id=peptide_chain)
            if coords is None:
                self.unreadable_poses.append(Path(pdb_path))
            all_coords.append(coords)

        for i in range(n):
            for j in range(i + 1, n):
                if all_coords[i] is None or all_coords[j] is None:
                    # Do NOT treat a missing chain as RMSD 0: that is exactly the
                    # bug that merged every pose into one cluster. Keep them apart.
                    rmsd = self._UNREADABLE_DISTANCE
                else:
                    rmsd = self._compute_rmsd(all_coords[i], all_coords[j])
                rmsd_matrix[i, j] = rmsd
                rmsd_matrix[j, i] = rmsd

        return rmsd_matrix


class ClusteringEngine:
    """Hierarchical clustering of poses."""

    @staticmethod
    def cluster_by_rmsd(
        rmsd_matrix: np.ndarray,
        cutoff_angstrom: float = 2.0,
        method: str = "ward",
    ) -> np.ndarray:
        """
        Cluster poses using hierarchical clustering.

        Args:
            rmsd_matrix: Square RMSD distance matrix
            cutoff_angstrom: Distance cutoff for cluster membership
            method: Linkage method ('ward', 'complete', 'average', 'single')

        Returns:
            Cluster assignment array of shape (N,) with cluster IDs

        Raises:
            ValueError: If inputs invalid
        """
        if rmsd_matrix.shape[0] < 2:
            # Single pose: assign to cluster 1
            return np.array([1])

        # Convert distance matrix to condensed form
        condensed_dist = squareform(rmsd_matrix)

        # Perform hierarchical clustering
        Z = linkage(condensed_dist, method=method)

        # Cut dendrogram at specified distance threshold
        clusters = fcluster(Z, cutoff_angstrom, criterion="distance")

        return clusters

    @staticmethod
    def get_cluster_stats(
        pose_infos: list[PoseInfo],
        cluster_ids: np.ndarray,
    ) -> dict:
        """
        Compute statistics for each cluster.

        Args:
            pose_infos: List of PoseInfo objects
            cluster_ids: Cluster assignment array

        Returns:
            Dictionary with cluster statistics
        """
        stats = {}

        for cluster_id in np.unique(cluster_ids):
            mask = cluster_ids == cluster_id
            poses_in_cluster = [pose_infos[i] for i, m in enumerate(mask) if m]

            scores = [pose.score for pose in poses_in_cluster]
            stats[int(cluster_id)] = {
                "num_poses": len(poses_in_cluster),
                "best_score": min(scores),
                "mean_score": np.mean(scores),
                "poses": [pose.pose_id for pose in poses_in_cluster],
            }

        return stats


class Top9Selector:
    """Select diverse Top-9 representative poses."""

    @staticmethod
    def select_top_n_diverse(
        pose_infos: list[PoseInfo],
        cluster_ids: np.ndarray,
        rmsd_matrix: np.ndarray,
        top_n: int = 9,
        diversity_floor_angstrom: float = 1.0,
    ) -> list[PoseInfo]:
        """
        Select top N diverse poses using cluster-based selection.

        Strategy:
        1. Sort clusters by best score (ascending)
        2. From each cluster, pick best pose
        3. Ensure selected poses are diverse (RMSD >= diversity_floor)
        4. Continue until top_n poses selected

        Args:
            pose_infos: List of PoseInfo objects with scores
            cluster_ids: Cluster assignment array
            rmsd_matrix: All-pairs RMSD matrix
            top_n: Number of poses to select
            diversity_floor_angstrom: Minimum RMSD between selected poses

        Returns:
            List of top N diverse PoseInfo objects, sorted by score
        """
        if not pose_infos:
            return []

        # Assign cluster IDs to pose_infos
        for pose, cluster_id in zip(pose_infos, cluster_ids, strict=False):
            pose.cluster_id = int(cluster_id)

        # Group poses by cluster
        cluster_map = {}
        for pose in pose_infos:
            cid = pose.cluster_id
            if cid not in cluster_map:
                cluster_map[cid] = []
            cluster_map[cid].append(pose)

        # Sort clusters by best score (ascending = better)
        clusters_sorted = sorted(
            cluster_map.items(),
            key=lambda x: min(p.score for p in x[1]),
        )

        # Greedy selection
        selected = []
        for _cluster_id, poses_in_cluster in clusters_sorted:
            # Get best pose in this cluster
            best_pose = min(poses_in_cluster, key=lambda p: p.score)

            # Check diversity constraint
            if selected:
                min_rmsd_to_selected = min(rmsd_matrix[best_pose.pose_id, s.pose_id] for s in selected)
                if min_rmsd_to_selected < diversity_floor_angstrom:
                    # Skip this pose (not diverse enough)
                    continue

            selected.append(best_pose)
            if len(selected) >= top_n:
                break

        # If fewer than top_n selected, fill with best from remaining clusters
        if len(selected) < top_n:
            all_unselected = [p for p in pose_infos if p not in selected]
            all_unselected.sort(key=lambda p: p.score)
            selected.extend(all_unselected[: top_n - len(selected)])

        # Sort by score for output
        selected.sort(key=lambda p: p.score)
        return selected[:top_n]


def run_clustering_pipeline(
    pose_pdb_files: list[Path],
    pose_scores: list[float],
    rmsd_cutoff: float = 2.0,
    top_n: int = 9,
    diversity_floor: float = 1.0,
    peptide_chain: str = RMSDCalculator.PEPTIDE_CHAIN_ID,
) -> dict:
    """
    Full clustering pipeline: compute RMSD, cluster, select top-N.

    Args:
        pose_pdb_files: List of PDB file paths
        pose_scores: Corresponding scores (lower = better)
        rmsd_cutoff: Distance threshold for clustering
        top_n: Number of poses to select
        diversity_floor: Minimum RMSD between selected poses

    Returns:
        Dictionary with clusters, selections, and statistics
    """
    if not pose_pdb_files:
        return {"error": "No poses provided"}

    # Create PoseInfo objects
    pose_infos = [
        PoseInfo(pose_id=i, pdb_path=path, score=score)
        for i, (path, score) in enumerate(zip(pose_pdb_files, pose_scores, strict=False))
    ]

    # Compute RMSD
    calc = RMSDCalculator()
    rmsd_matrix = calc.compute_pairwise_rmsd(pose_pdb_files, peptide_chain=peptide_chain)

    # Cluster
    engine = ClusteringEngine()
    cluster_ids = engine.cluster_by_rmsd(rmsd_matrix, cutoff_angstrom=rmsd_cutoff)
    cluster_stats = engine.get_cluster_stats(pose_infos, cluster_ids)

    # Select top-N diverse
    selector = Top9Selector()
    selected = selector.select_top_n_diverse(
        pose_infos,
        cluster_ids,
        rmsd_matrix,
        top_n=top_n,
        diversity_floor_angstrom=diversity_floor,
    )

    return {
        "num_poses": len(pose_infos),
        "num_clusters": len(np.unique(cluster_ids)),
        "cluster_stats": cluster_stats,
        "selected_poses": [
            {
                "pose_id": p.pose_id,
                "pdb_path": str(p.pdb_path),
                "score": p.score,
                "cluster_id": p.cluster_id,
                "rank": i + 1,
            }
            for i, p in enumerate(selected)
        ],
        "rmsd_matrix_shape": rmsd_matrix.shape,
    }
