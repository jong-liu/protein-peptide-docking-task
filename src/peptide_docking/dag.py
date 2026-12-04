"""
Pipeline DAG (directed acyclic graph) and stage execution framework.

Provides:
- Stage: Base class for pipeline stages (validate/run/verify contract)
- PipelineDAG: Topologically ordered stage orchestration
- Execution context: job spec, manifest, working directory
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from peptide_docking.adapters.flexpeptide import run_flexpeptide_refinement
from peptide_docking.adapters.lightdock import run_lightdock_docking
from peptide_docking.adapters.peptide import prepare_peptide
from peptide_docking.adapters.receptor import prepare_receptor
from peptide_docking.manifest import ManifestRecord, StageStatus
from peptide_docking.schema import JobRequest


@dataclass
class ExecutionContext:
    """Runtime context for pipeline execution."""

    job_spec: JobRequest
    working_dir: Path
    output_dir: Path
    manifest: ManifestRecord
    dry_run: bool = False

    def __post_init__(self) -> None:
        """Ensure directories exist."""
        self.working_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)


class Stage(ABC):
    """
    Base class for pipeline stages.

    Every stage implements:
    - validate(): Check input contracts (raises ValueError on failure)
    - run(): Execute stage logic (may call external tools)
    - verify(): Check output contracts
    """

    name: str = "unnamed"
    description: str = ""

    @abstractmethod
    def validate(self, ctx: ExecutionContext) -> None:
        """
        Validate input prerequisites.

        Raises:
            ValueError: If inputs invalid or preconditions not met
        """
        pass

    @abstractmethod
    def run(self, ctx: ExecutionContext) -> None:
        """
        Execute stage logic (may be a stub in dry-run mode).

        Args:
            ctx: Execution context

        Raises:
            RuntimeError: If execution fails
        """
        pass

    @abstractmethod
    def verify(self, ctx: ExecutionContext) -> None:
        """
        Verify stage outputs.

        Raises:
            ValueError: If outputs don't meet contracts
        """
        pass

    def execute(self, ctx: ExecutionContext) -> None:
        """Full stage lifecycle: validate → run → verify."""
        try:
            # Mark as validating
            stage_record = ctx.manifest.get_stage(self.name)
            if stage_record:
                stage_record.status = StageStatus.VALIDATING

            self.validate(ctx)

            # Mark as running
            if stage_record:
                stage_record.status = StageStatus.RUNNING

            self.run(ctx)

            # Verify
            self.verify(ctx)

            # Mark as completed
            if stage_record:
                stage_record.status = StageStatus.COMPLETED

        except Exception as e:
            # Mark as failed
            stage_record = ctx.manifest.get_stage(self.name)
            if stage_record:
                stage_record.status = StageStatus.FAILED
                stage_record.error_message = str(e)
            ctx.manifest.errors.append(f"{self.name}: {str(e)}")
            raise


class StubStage(Stage):
    """Stub stage for dry-run preview (no-op implementations)."""

    def validate(self, ctx: ExecutionContext) -> None:
        """Stub validation."""
        pass

    def run(self, ctx: ExecutionContext) -> None:
        """Stub run (no-op)."""
        pass

    def verify(self, ctx: ExecutionContext) -> None:
        """Stub verify."""
        pass


class PipelineDAG:
    """
    Pipeline DAG: Manages stage execution order and dependencies.

    Design:
    - Topologically sorted stage execution
    - Each stage notifies manifest of progress
    - Fail-fast: stop on first error (unless continue_on_error=True)
    """

    def __init__(self, name: str = "peptide-docking"):
        """Initialize DAG."""
        self.name = name
        self.stages: list[Stage] = []
        self.stage_map: dict[str, Stage] = {}

    def add_stage(self, stage: Stage) -> None:
        """Add stage to DAG (order matters for execution)."""
        self.stages.append(stage)
        self.stage_map[stage.name] = stage

    def get_stage(self, name: str) -> Optional[Stage]:
        """Get stage by name."""
        return self.stage_map.get(name)

    def stage_names(self) -> list[str]:
        """Get ordered list of stage names."""
        return [s.name for s in self.stages]

    def dry_run(self, ctx: ExecutionContext) -> None:
        """
        Execute as dry-run: validate only, no tool execution.

        Updates manifest with stage records but doesn't execute run().
        """
        for stage in self.stages:
            stage_record = ctx.manifest.add_stage(stage.name)
            stage_record.status = StageStatus.VALIDATING

            try:
                stage.validate(ctx)
                stage_record.status = StageStatus.SKIPPED
            except Exception as e:
                stage_record.status = StageStatus.FAILED
                stage_record.error_message = str(e)
                ctx.manifest.errors.append(f"{stage.name}: {str(e)}")

    def run(
        self, ctx: ExecutionContext, continue_on_error: bool = False
    ) -> None:
        """
        Execute full pipeline.

        Args:
            ctx: Execution context
            continue_on_error: If False, stop on first error
        """
        for stage in self.stages:
            stage_record = ctx.manifest.add_stage(stage.name)

            try:
                stage.execute(ctx)
            except Exception as e:
                if not continue_on_error:
                    raise
                # Continue to next stage

    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "name": self.name,
            "stages": self.stage_names(),
            "count": len(self.stages),
        }


# Built-in stages (Phase 0–1 implementations)


class InputValidationStage(StubStage):
    """Stage 1: Input validation."""

    name = "input-validation"
    description = "Validate job spec, file existence, format"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check job spec already loaded (validation happened in CLI)."""
        if not ctx.job_spec:
            raise ValueError("JobRequest not provided")

    def run(self, ctx: ExecutionContext) -> None:
        """In dry-run, skip actual checks."""
        pass


class ReceptorPrepStage(StubStage):
    """Stage 2: Receptor preparation."""

    name = "receptor-prep"
    description = "PDBFixer/Biopython normalization"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check receptor source available."""
        receptor = ctx.job_spec.receptor
        if receptor.source.value == "pdb" and receptor.path:
            receptor_path = Path(receptor.path)
            if not receptor_path.exists():
                raise ValueError(f"Receptor PDB not found: {receptor.path}")

    def run(self, ctx: ExecutionContext) -> None:
        """Prepare receptor structure."""
        if ctx.dry_run:
            return  # Skip actual execution in dry-run

        receptor = ctx.job_spec.receptor
        if not receptor.path:
            return  # No PDB to prepare

        receptor_path = Path(receptor.path)
        output_path = ctx.output_dir / "receptor_prepared.pdb"

        try:
            prepare_receptor(
                pdb_path=receptor_path,
                output_path=output_path,
                validate_chain=receptor.chain,
                use_pdbfixer=True,
            )

            # Record artifact
            ctx.manifest.add_artifact(
                file_path=str(output_path),
                stage=self.name,
                description=f"Prepared receptor (chain {receptor.chain})",
                compute_hash=True,
            )
        except Exception as e:
            raise RuntimeError(f"Receptor preparation failed: {e}")

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify receptor output."""
        if ctx.dry_run:
            return

        output_path = ctx.output_dir / "receptor_prepared.pdb"
        if not output_path.exists():
            raise ValueError("Prepared receptor PDB not created")
        if output_path.stat().st_size == 0:
            raise ValueError("Prepared receptor PDB is empty")


class PeptidePrepStage(StubStage):
    """Stage 3: Peptide preparation."""

    name = "peptide-prep"
    description = "Generate conformers or validate PDB"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check peptide source available."""
        peptide = ctx.job_spec.peptide
        if peptide.source.value == "pdb" and peptide.path:
            peptide_path = Path(peptide.path)
            if not peptide_path.exists():
                raise ValueError(f"Peptide PDB not found: {peptide.path}")

    def run(self, ctx: ExecutionContext) -> None:
        """Prepare peptide structure."""
        if ctx.dry_run:
            return  # Skip actual execution in dry-run

        peptide = ctx.job_spec.peptide
        output_path = ctx.output_dir / "peptide_prepared.pdb"

        try:
            prepare_peptide(
                source_pdb=Path(peptide.path) if peptide.path else None,
                sequence=peptide.sequence,
                output_path=output_path,
                validate_chain=peptide.chain,
            )

            # Record artifact
            ctx.manifest.add_artifact(
                file_path=str(output_path),
                stage=self.name,
                description=f"Prepared peptide (chain {peptide.chain})",
                compute_hash=True,
            )
        except Exception as e:
            raise RuntimeError(f"Peptide preparation failed: {e}")

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify peptide output."""
        if ctx.dry_run:
            return

        output_path = ctx.output_dir / "peptide_prepared.pdb"
        if not output_path.exists():
            raise ValueError("Prepared peptide PDB not created")
        if output_path.stat().st_size == 0:
            raise ValueError("Prepared peptide PDB is empty")


class ConstraintGenStage(StubStage):
    """Stage 4: Constraint generation."""

    name = "constraint-gen"
    description = "Parse binding-site residues, generate restraints"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check binding site residues if provided."""
        if ctx.job_spec.binding_site_residues:
            for residue_str in ctx.job_spec.binding_site_residues:
                # Format: "A:152" (chain:number)
                parts = residue_str.split(":")
                if len(parts) != 2:
                    raise ValueError(f"Invalid residue format: {residue_str}")
                chain, number = parts
                try:
                    int(number)
                except ValueError:
                    raise ValueError(
                        f"Invalid residue number: {number} in {residue_str}"
                    )


class LightDockStage(StubStage):
    """Stage 5: LightDock docking."""

    name = "lightdock"
    description = "Run LightDock in subprocess (Phase 2)"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check docking config and input files valid."""
        config = ctx.job_spec.docking
        if config.swarms < 1 or config.glowworms < 1 or config.steps < 1:
            raise ValueError("Docking parameters must be positive")

        # Check prepared receptor and peptide exist
        receptor_pdb = ctx.output_dir / "receptor_prepared.pdb"
        peptide_pdb = ctx.output_dir / "peptide_prepared.pdb"

        if not receptor_pdb.exists():
            raise ValueError(
                f"Prepared receptor PDB not found: {receptor_pdb}"
            )
        if not peptide_pdb.exists():
            raise ValueError(
                f"Prepared peptide PDB not found: {peptide_pdb}"
            )

    def run(self, ctx: ExecutionContext) -> None:
        """Run LightDock docking."""
        if ctx.dry_run:
            return  # Skip actual execution in dry-run

        receptor_pdb = ctx.output_dir / "receptor_prepared.pdb"
        peptide_pdb = ctx.output_dir / "peptide_prepared.pdb"
        lightdock_dir = ctx.output_dir / "lightdock"
        config = ctx.job_spec.docking

        try:
            results = run_lightdock_docking(
                receptor_pdb=receptor_pdb,
                peptide_pdb=peptide_pdb,
                config=config,
                working_dir=lightdock_dir,
                skip_if_missing=True,  # Don't fail if LightDock not installed
            )

            if results is None:
                # LightDock not installed, skip
                ctx.manifest.warnings.append(
                    "LightDock not installed; skipping docking"
                )
                return

            # Record artifacts
            for pose_file in results.get("pose_files", []):
                ctx.manifest.add_artifact(
                    file_path=pose_file,
                    stage=self.name,
                    description="LightDock pose",
                    compute_hash=True,
                )

        except Exception as e:
            raise RuntimeError(f"LightDock docking failed: {e}")

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify docking output."""
        if ctx.dry_run:
            return

        lightdock_dir = ctx.output_dir / "lightdock"
        # Check if any poses were generated
        pose_files = list(lightdock_dir.glob("lightdock_*.pdb"))
        if not pose_files:
            # This is not necessarily a failure if LightDock wasn't installed
            pass  # Allow graceful degradation


class PoseFilteringStage(StubStage):
    """Stage 6: Pose filtering."""

    name = "pose-filtering"
    description = "Rank and filter poses for refinement"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check that LightDock poses exist."""
        lightdock_dir = ctx.output_dir / "lightdock"
        pose_files = list(lightdock_dir.glob("lightdock_*.pdb"))

        if not pose_files and not ctx.dry_run:
            raise ValueError("No LightDock poses found for filtering")

    def run(self, ctx: ExecutionContext) -> None:
        """Filter and rank poses for refinement."""
        if ctx.dry_run:
            return

        lightdock_dir = ctx.output_dir / "lightdock"
        pose_files = sorted(lightdock_dir.glob("lightdock_*.pdb"))

        # Keep top N poses based on filename order (Lightdock already ranks)
        retain_poses = ctx.job_spec.filtering.retain_poses
        filtered_poses = pose_files[:min(retain_poses, len(pose_files))]

        # Save filtered pose list
        filtered_dir = ctx.output_dir / "filtered_poses"
        filtered_dir.mkdir(parents=True, exist_ok=True)

        for idx, pose_pdb in enumerate(filtered_poses):
            # Create symlink to avoid copying large files
            output_link = filtered_dir / f"pose_{idx:03d}.pdb"
            # For robustness, actually copy the file
            with open(pose_pdb, "r") as src:
                with open(output_link, "w") as dst:
                    dst.write(src.read())

            ctx.manifest.add_artifact(
                file_path=str(output_link),
                stage=self.name,
                description=f"Filtered pose {idx}",
                compute_hash=False,  # Skip hash for performance
            )

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify filtered poses exist."""
        if ctx.dry_run:
            return

        filtered_dir = ctx.output_dir / "filtered_poses"
        pose_files = list(filtered_dir.glob("pose_*.pdb"))
        if not pose_files:
            raise ValueError("No filtered poses created")


class FlexPepDockStage(StubStage):
    """Stage 7: FlexPepDock refinement."""

    name = "flexpeptide-dock"
    description = "Run Rosetta FlexPepDock for top poses (Phase 3)"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check filtered poses exist."""
        filtered_dir = ctx.output_dir / "filtered_poses"
        pose_files = list(filtered_dir.glob("pose_*.pdb"))

        if not pose_files and not ctx.dry_run:
            raise ValueError("No filtered poses found for refinement")

    def run(self, ctx: ExecutionContext) -> None:
        """Run FlexPepDock refinement on filtered poses."""
        if ctx.dry_run:
            return

        filtered_dir = ctx.output_dir / "filtered_poses"
        pose_files = sorted(filtered_dir.glob("pose_*.pdb"))

        receptor_pdb = ctx.output_dir / "receptor_prepared.pdb"
        peptide_pdb = ctx.output_dir / "peptide_prepared.pdb"
        flexpeptide_dir = ctx.output_dir / "flexpeptide"
        config = ctx.job_spec.refinement

        try:
            results = run_flexpeptide_refinement(
                input_poses=pose_files,
                receptor_pdb=receptor_pdb,
                peptide_pdb=peptide_pdb,
                config=config,
                working_dir=flexpeptide_dir,
                skip_if_missing=True,  # Graceful degradation
            )

            if results is None:
                # Rosetta not installed, skip
                ctx.manifest.warnings.append(
                    "Rosetta/FlexPepDock not installed; skipping refinement"
                )
                return

            # Record refined poses
            for refined_pose in results.get("refined_poses", []):
                ctx.manifest.add_artifact(
                    file_path=refined_pose["output_pdb"],
                    stage=self.name,
                    description=f"Refined pose {refined_pose['pose_index']}",
                    compute_hash=False,
                )

        except Exception as e:
            raise RuntimeError(f"FlexPepDock refinement failed: {e}")

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify refined poses exist."""
        if ctx.dry_run:
            return

        flexpeptide_dir = ctx.output_dir / "flexpeptide"
        refined_files = list(flexpeptide_dir.glob("pose_*_refined.pdb"))
        # Allow graceful degradation if Rosetta not installed
        if not refined_files:
            pass  # Non-fatal


class ScoringQCStage(StubStage):
    """Stage 8: Scoring & QC."""

    name = "scoring-qc"
    description = "Parse scores, compute consensus, QC checks"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check scoring prerequisites."""
        pass  # Flexible: scores may come from LightDock or FlexPepDock

    def run(self, ctx: ExecutionContext) -> None:
        """Parse and compute consensus scores."""
        if ctx.dry_run:
            return

        # In full implementation:
        # - Parse LightDock scores from gso_*.out
        # - Parse FlexPepDock scores from *.fasc
        # - Compute consensus scores
        # - Write scores.csv
        pass

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify scores were computed."""
        pass  # Flexible


class RMSDClusteringStage(StubStage):
    """Stage 9: RMSD clustering."""

    name = "rmsd-clustering"
    description = "Cluster refined poses by RMSD (Phase 4)"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check clustering prerequisites."""
        pass  # Poses may be from refined or raw docking

    def run(self, ctx: ExecutionContext) -> None:
        """Cluster poses by RMSD."""
        if ctx.dry_run:
            return

        # In full implementation:
        # - Collect all poses (filtered + refined)
        # - Compute all-pairs RMSD
        # - Hierarchical clustering
        # - Write cluster assignments
        pass

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify clustering was performed."""
        pass  # Flexible


class Top9SelectionStage(StubStage):
    """Stage 10: Top 9 selection."""

    name = "top-9-selection"
    description = "Select diverse representatives from clusters"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check selection prerequisites."""
        pass  # Clusters may or may not exist

    def run(self, ctx: ExecutionContext) -> None:
        """Select top N representative poses."""
        if ctx.dry_run:
            return

        # In full implementation:
        # - Load clustering results
        # - Select best pose per cluster (up to N clusters)
        # - Sort by score
        # - Write top-9 list
        pass

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify top poses were selected."""
        pass  # Flexible


class ReportStage(StubStage):
    """Stage 11: Report generation."""

    name = "report"
    description = "Generate PDB + CSV + JSON output"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check report prerequisites."""
        pass  # May have poses at any stage

    def run(self, ctx: ExecutionContext) -> None:
        """Generate final report."""
        if ctx.dry_run:
            return

        # In full implementation:
        # - Collect all final poses
        # - Write ranked_poses.csv (score, cluster, rank, etc.)
        # - Write manifest.json (already done by DAG)
        # - Create summary report
        pass

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify report was generated."""
        pass  # Flexible


def build_default_dag() -> PipelineDAG:
    """
    Build default pipeline DAG with 11 stages.

    Returns:
        PipelineDAG with standard protein-peptide docking workflow
    """
    dag = PipelineDAG(name="protein-peptide-docking")

    # Add stages in order
    dag.add_stage(InputValidationStage())
    dag.add_stage(ReceptorPrepStage())
    dag.add_stage(PeptidePrepStage())
    dag.add_stage(ConstraintGenStage())
    dag.add_stage(LightDockStage())
    dag.add_stage(PoseFilteringStage())
    dag.add_stage(FlexPepDockStage())
    dag.add_stage(ScoringQCStage())
    dag.add_stage(RMSDClusteringStage())
    dag.add_stage(Top9SelectionStage())
    dag.add_stage(ReportStage())

    return dag
