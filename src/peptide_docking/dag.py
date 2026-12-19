"""
Pipeline DAG (directed acyclic graph) and stage execution framework.

Provides:
- Stage: Base class for pipeline stages (validate/run/verify contract)
- PipelineDAG: Topologically ordered stage orchestration
- Execution context: job spec, manifest, working directory
"""

import json
import math
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from peptide_docking.adapters.clustering import (
    ClusteringEngine,
    RMSDCalculator,
)
from peptide_docking.adapters.flexpeptide import run_flexpeptide_refinement
from peptide_docking.adapters.lightdock import PEPTIDE_CHAIN_ID, run_lightdock_docking
from peptide_docking.adapters.peptide import prepare_peptide
from peptide_docking.adapters.receptor import prepare_receptor
from peptide_docking.adapters.report import ReportGenerator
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
        self,
        ctx: ExecutionContext,
        continue_on_error: bool = False,
        on_stage=None,
    ) -> None:
        """
        Execute full pipeline.

        Args:
            ctx: Execution context
            continue_on_error: If False, stop on first error
            on_stage: Optional progress callback invoked as
                ``on_stage(stage_name, index, total, status)`` once when each
                stage starts (status="running") and again when it settles
                (status="completed"/"failed"). Lets a caller persist live
                progress for a job without the DAG knowing how it is stored.
        """
        total = len(self.stages)
        for index, stage in enumerate(self.stages):
            ctx.manifest.add_stage(stage.name)

            if on_stage:
                on_stage(stage.name, index, total, "running")

            try:
                stage.execute(ctx)
            except Exception:
                if on_stage:
                    on_stage(stage.name, index, total, "failed")
                if not continue_on_error:
                    raise
                # Continue to next stage
            else:
                if on_stage:
                    on_stage(stage.name, index, total, "completed")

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

        # There is no structure-prediction step in this pipeline, so a receptor
        # given as a sequence cannot be turned into a structure. run() below
        # returns early when there is no path, which previously made such a job
        # "succeed" with no prepared receptor at all and fail later inside
        # LightDock with an unrelated message.
        if receptor.source.value == "sequence":
            raise ValueError(
                "Receptor from sequence is not supported: this pipeline has no "
                "structure-prediction step. Supply the receptor as a PDB file."
            )

        if receptor.source.value == "pdb":
            if not receptor.path:
                raise ValueError("Receptor source is 'pdb' but no path was given")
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
            # Isolate the chosen receptor chain and relabel it to "A". This lets
            # a multi-chain structure (e.g. an RCSB complex) be reduced to the one
            # chain the user selected, which then becomes the canonical receptor
            # chain "A" downstream — restraints, RMSD clustering and FlexPepDock
            # all key off chain A/B (see lightdock adapter RECEPTOR_CHAIN_ID).
            canonical_chain = "A"
            prepare_receptor(
                pdb_path=receptor_path,
                output_path=output_path,
                validate_chain=receptor.chain,
                use_pdbfixer=True,
                extract_chain=receptor.chain,
                relabel_chain=canonical_chain,
            )

            # Record artifact
            relabel_note = (
                f"chain {receptor.chain} → {canonical_chain}"
                if receptor.chain != canonical_chain
                else f"chain {canonical_chain}"
            )
            ctx.manifest.add_artifact(
                file_path=str(output_path),
                stage=self.name,
                description=f"Prepared receptor ({relabel_note}, single chain)",
                compute_hash=True,
            )
        except Exception as e:
            raise RuntimeError(f"Receptor preparation failed: {e}") from e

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

        # The whole pipeline keys the peptide off chain "B" (lightdock adapter
        # PEPTIDE_CHAIN_ID, normalize_complex, RMSD clustering). An uploaded PDB
        # may use any chain, so isolate the chosen chain and relabel it to B;
        # a sequence-built conformer is already emitted as B.
        is_pdb = peptide.source.value == "pdb" and peptide.path
        try:
            if is_pdb:
                prepare_peptide(
                    source_pdb=Path(peptide.path),
                    sequence=None,
                    output_path=output_path,
                    extract_chain=peptide.chain,
                    relabel_chain=PEPTIDE_CHAIN_ID,
                    validate_chain=PEPTIDE_CHAIN_ID,
                )
                desc = f"Prepared peptide (uploaded chain {peptide.chain} → {PEPTIDE_CHAIN_ID})"
            else:
                init_output_path = ctx.output_dir / "peptide_init_00.pdb"
                prepare_peptide(
                    source_pdb=None,
                    sequence=peptide.sequence,
                    output_path=init_output_path,
                    conformer_count=peptide.conformer_count,
                    validate_chain=PEPTIDE_CHAIN_ID,
                    structure_method=peptide.structure_method.value,
                )
                shutil.copy2(init_output_path, output_path)

                # Describe by the method that actually produced the structure
                # (ESMFold may have fallen back to the extended builder).
                init_summary_path = init_output_path.with_suffix(".json")
                desc = "Prepared peptide (sequence-derived, chain B)"
                if init_summary_path.is_file():
                    try:
                        meta = json.loads(init_summary_path.read_text())
                    except (OSError, ValueError):
                        meta = {}
                    builder = meta.get("builder", "")
                    if meta.get("method") == "esmfold" and "fallback_from" not in meta:
                        plddt = meta.get("mean_plddt")
                        plddt_txt = f", mean pLDDT {plddt}" if plddt is not None else ""
                        desc = f"Prepared peptide (ESMFold predicted, chain B{plddt_txt})"
                    elif "fallback_from" in meta:
                        desc = "Prepared peptide (extended backbone, chain B; ESMFold fell back)"
                    elif builder == "PeptideBuilder":
                        desc = "Prepared peptide (extended backbone, chain B)"
                    ctx.manifest.add_artifact(
                        file_path=str(init_summary_path),
                        stage=self.name,
                        description="Sequence-derived peptide conformer metadata",
                        compute_hash=True,
                    )

            # Record artifact
            ctx.manifest.add_artifact(
                file_path=str(output_path),
                stage=self.name,
                description=desc,
                compute_hash=True,
            )
        except Exception as e:
            raise RuntimeError(f"Peptide preparation failed: {e}") from e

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

    # Filename, relative to the job output directory, of the generated
    # LightDock restraints file.
    RESTRAINTS_FILENAME = "binding_site_restraints.txt"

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
                    raise ValueError(f"Invalid residue number: {number} in {residue_str}") from None

    def run(self, ctx: ExecutionContext) -> None:
        """Write the binding-site restraints file LightDock consumes.

        LightDock wants "R <chain>.<RESNAME>.<number>" lines, so the three-letter
        residue name has to come from the prepared receptor; the job spec only
        carries chain and number. Previously this stage validated the format and
        produced nothing, so the binding site never reached the docking engine.
        """
        if ctx.dry_run:
            return

        residues = ctx.job_spec.binding_site_residues
        if not residues:
            return

        receptor_pdb = ctx.output_dir / "receptor_prepared.pdb"
        if not receptor_pdb.is_file():
            raise ValueError(f"Cannot generate restraints: prepared receptor not found at {receptor_pdb}")

        # (chain, residue number) -> residue name, from PDB column positions.
        residue_names: dict[tuple[str, int], str] = {}
        for line in receptor_pdb.read_text().splitlines():
            if not line.startswith(("ATOM", "HETATM")):
                continue
            try:
                resname = line[17:20].strip().upper()
                chain = line[21].strip().upper()
                resnum = int(line[22:26])
            except (IndexError, ValueError):
                continue
            residue_names.setdefault((chain, resnum), resname)

        lines: list[str] = []
        missing: list[str] = []
        for residue_str in residues:
            chain, number = residue_str.split(":")
            chain = chain.strip().upper()
            resnum = int(number)
            resname = residue_names.get((chain, resnum))
            if resname is None:
                missing.append(residue_str)
                continue
            lines.append(f"R {chain}.{resname}.{resnum}")

        if missing:
            raise ValueError("Binding-site residues not present in the prepared receptor: " f"{', '.join(missing)}")

        restraints_path = ctx.output_dir / self.RESTRAINTS_FILENAME
        restraints_path.write_text("\n".join(lines) + "\n")

        ctx.manifest.add_artifact(
            file_path=restraints_path,
            stage=self.name,
            description=f"LightDock binding-site restraints ({len(lines)} residues)",
            compute_hash=True,
        )


def lightdock_pose_files(ctx: "ExecutionContext") -> list[Path]:
    """Ranked LightDock complexes for this job, best first.

    The adapter publishes them as lightdock/poses/pose_NNN.pdb; the zero-padded
    names make lexical sorting match rank order.
    """
    poses_dir = ctx.output_dir / "lightdock" / "poses"
    if not poses_dir.is_dir():
        return []
    return sorted(poses_dir.glob("pose_*.pdb"))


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
            raise ValueError(f"Prepared receptor PDB not found: {receptor_pdb}")
        if not peptide_pdb.exists():
            raise ValueError(f"Prepared peptide PDB not found: {peptide_pdb}")

    def run(self, ctx: ExecutionContext) -> None:
        """Run LightDock docking."""
        if ctx.dry_run:
            return  # Skip actual execution in dry-run

        receptor_pdb = ctx.output_dir / "receptor_prepared.pdb"
        peptide_pdb = ctx.output_dir / "peptide_prepared.pdb"
        lightdock_dir = ctx.output_dir / "lightdock"
        config = ctx.job_spec.docking

        # Pass the binding site through, when constraint-gen produced one.
        restraints_path = ctx.output_dir / ConstraintGenStage.RESTRAINTS_FILENAME
        restraints_file = restraints_path if restraints_path.is_file() else None

        try:
            results = run_lightdock_docking(
                receptor_pdb=receptor_pdb,
                peptide_pdb=peptide_pdb,
                config=config,
                working_dir=lightdock_dir,
                skip_if_missing=True,  # Don't fail if LightDock not installed
                # Generate as many ranked complexes as filtering will retain.
                top_n=ctx.job_spec.filtering.retain_poses,
                restraints_file=restraints_file,
            )

            if results is None:
                # LightDock not installed, skip
                ctx.manifest.warnings.append("LightDock not installed; skipping docking")
                return

            # Make the real cost visible: with binding-site restraints LightDock
            # picks swarms around each restrained residue, so the count it runs
            # can differ from the configured budget.
            actual_swarms = results.get("num_swarms")
            if actual_swarms and actual_swarms != config.swarms:
                ctx.manifest.warnings.append(
                    f"LightDock ran {actual_swarms} swarms "
                    f"(configured {config.swarms}); with binding-site restraints "
                    "the engine selects swarms per restrained residue."
                )

            # Record artifacts
            for pose_file in results.get("pose_files", []):
                ctx.manifest.add_artifact(
                    file_path=pose_file,
                    stage=self.name,
                    description="LightDock pose",
                    compute_hash=True,
                )

        except Exception as e:
            raise RuntimeError(f"LightDock docking failed: {e}") from e

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify docking output."""
        if ctx.dry_run:
            return

        # Poses live in lightdock/poses/; the lightdock_*.pdb files at the top
        # level are LightDock's processed *input* structures, not poses, so
        # globbing for those reported success whenever setup had merely run.
        pose_files = list(lightdock_pose_files(ctx))
        if not pose_files:
            # This is not necessarily a failure if LightDock wasn't installed
            pass  # Allow graceful degradation


class PoseFilteringStage(StubStage):
    """Stage 6: Pose filtering."""

    name = "pose-filtering"
    description = "Rank and filter poses for refinement"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check that LightDock poses exist."""
        pose_files = lightdock_pose_files(ctx)

        if not pose_files and not ctx.dry_run:
            # The docking stage runs with skip_if_missing=True, so a missing
            # LightDock install leaves a warning and no poses, and the failure
            # only surfaces here. Name the real cause instead of reporting an
            # empty directory.
            if any("LightDock not installed" in w for w in ctx.manifest.warnings):
                raise ValueError(
                    "No LightDock poses: LightDock is not installed, so the "
                    "docking stage was skipped. Install it into a Python <=3.11 "
                    "environment and set LIGHTDOCK_PATH, then resubmit."
                )
            raise ValueError("No LightDock poses found for filtering")

    def run(self, ctx: ExecutionContext) -> None:
        """Filter and rank poses for refinement."""
        if ctx.dry_run:
            return

        # Already ordered best-first by LightDock's scoring rank.
        pose_files = lightdock_pose_files(ctx)

        retain_poses = ctx.job_spec.filtering.retain_poses
        filtered_poses = pose_files[: min(retain_poses, len(pose_files))]

        # LightDock rigid-body score per source pose, so the filtered copies can
        # carry it even though they are renamed. Keyed by the source pose's own
        # file name (pose_001.pdb ...), as written in the engine's ranking.json.
        ld_score_by_source: dict[str, float] = {}
        ranking_file = ctx.output_dir / "lightdock" / "poses" / "ranking.json"
        if ranking_file.is_file():
            try:
                for entry in json.loads(ranking_file.read_text()):
                    pose, score = entry.get("pose"), entry.get("score")
                    if pose is not None and score is not None:
                        ld_score_by_source[pose] = score
            except (json.JSONDecodeError, OSError):
                pass

        # Save filtered pose list
        filtered_dir = ctx.output_dir / "filtered_poses"
        filtered_dir.mkdir(parents=True, exist_ok=True)

        # Map each filtered copy's name to its LightDock score. The filtering
        # here renames pose_001.pdb (best) -> pose_000.pdb etc., so clustering and
        # top-selection -- which see only the filtered names -- otherwise lose the
        # score. Persisted alongside the poses as scores.json.
        filtered_scores: dict[str, dict] = {}

        for idx, pose_pdb in enumerate(filtered_poses):
            # Create symlink to avoid copying large files
            output_link = filtered_dir / f"pose_{idx:03d}.pdb"
            # For robustness, actually copy the file
            with open(pose_pdb, "r") as src:
                with open(output_link, "w") as dst:
                    dst.write(src.read())

            filtered_scores[output_link.name] = {
                "lightdock_score": ld_score_by_source.get(pose_pdb.name),
                "source_pose": pose_pdb.name,
            }

            ctx.manifest.add_artifact(
                file_path=str(output_link),
                stage=self.name,
                description=f"Filtered pose {idx}",
                compute_hash=False,  # Skip hash for performance
            )

        (filtered_dir / "scores.json").write_text(json.dumps(filtered_scores, indent=2))

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify filtered poses exist."""
        if ctx.dry_run:
            return

        filtered_dir = ctx.output_dir / "filtered_poses"
        pose_files = list(filtered_dir.glob("pose_*.pdb"))
        if not pose_files:
            raise ValueError("No filtered poses created")


class LightDockComplexExportStage(StubStage):
    """Stage 6b: export top-N rigid-body LightDock complexes when refinement is off.

    When a job opts out of FlexPepDock refinement, the rigid-body LightDock poses
    are the final deliverable. They are already receptor(chain A)+peptide(chain B)
    complexes ranked best-first, so this stage copies the top
    ``output.top_complexes`` of them into a dedicated ``lightdock_complexes/``
    folder (plus a score index CSV). That gives the user a clean, self-contained
    set of combined-complex PDBs without digging through the engine working dir,
    and -- unlike the cluster-based top-selection -- it always yields up to N
    poses rather than collapsing to one representative per cluster.

    When refinement IS enabled this stage is a no-op: the refined poses are the
    deliverable instead.
    """

    name = "lightdock-complex-export"
    description = "Export top-N rigid-body LightDock complexes (when refinement off)"
    OUTPUT_DIRNAME = "lightdock_complexes"

    def validate(self, ctx: ExecutionContext) -> None:
        """No prerequisites: this is a best-effort output-only stage."""
        pass

    def run(self, ctx: ExecutionContext) -> None:
        if ctx.dry_run:
            return

        # Only emit when the job chose NOT to refine; otherwise the refined
        # poses (not these rigid-body ones) are the deliverable.
        if ctx.job_spec.refinement.enabled:
            return

        poses = lightdock_pose_files(ctx)  # ranked best-first, already complexes
        if not poses:
            ctx.manifest.warnings.append("Refinement off but no LightDock poses were available to export")
            return

        # pose filename -> LightDock score, for the index CSV.
        scores: dict[str, float] = {}
        ranking_file = ctx.output_dir / "lightdock" / "poses" / "ranking.json"
        if ranking_file.is_file():
            try:
                for entry in json.loads(ranking_file.read_text()):
                    pose, score = entry.get("pose"), entry.get("score")
                    if pose is not None and score is not None:
                        scores[pose] = score
            except (json.JSONDecodeError, OSError):
                pass

        top_n = ctx.job_spec.output.top_complexes
        out_dir = ctx.output_dir / self.OUTPUT_DIRNAME
        out_dir.mkdir(parents=True, exist_ok=True)

        csv_lines = ["rank,filename,source_pose,lightdock_score"]
        selected = poses[:top_n]
        for rank, src in enumerate(selected, start=1):
            dst = out_dir / f"complex_{rank:02d}.pdb"
            shutil.copyfile(src, dst)
            score = scores.get(src.name)
            csv_lines.append(f"{rank},{dst.name},{src.name},{'' if score is None else score}")
            ctx.manifest.add_artifact(
                file_path=str(dst),
                stage=self.name,
                description=(
                    f"Rigid-body LightDock complex rank {rank}" + (f" (score={score})" if score is not None else "")
                ),
                compute_hash=False,
            )

        index_csv = out_dir / "complexes.csv"
        index_csv.write_text("\n".join(csv_lines) + "\n")
        ctx.manifest.add_artifact(
            file_path=str(index_csv),
            stage=self.name,
            description=f"Index of {len(selected)} exported LightDock complexes",
            compute_hash=False,
        )

    def verify(self, ctx: ExecutionContext) -> None:
        if ctx.dry_run or ctx.job_spec.refinement.enabled:
            return
        # If there were poses to export, the folder must exist.
        if lightdock_pose_files(ctx) and not (ctx.output_dir / self.OUTPUT_DIRNAME).is_dir():
            raise ValueError("LightDock complex export produced no output folder")


class FlexPepDockStage(StubStage):
    """Stage 7: FlexPepDock refinement."""

    name = "flexpeptide-dock"
    description = "Run Rosetta FlexPepDock for top poses (Phase 3)"

    # Recorded in the manifest when PyRosetta is absent, and checked by
    # verify() to tell "legitimately skipped" from "ran and produced nothing".
    SKIP_WARNING = "Rosetta/FlexPepDock not installed; skipping refinement"

    # Recorded when the user turned refinement off (refinement.enabled=False).
    # Like SKIP_WARNING it marks a legitimate skip for verify(); downstream
    # clustering/selection then fall back to the filtered LightDock poses.
    DISABLED_NOTE = "Refinement disabled by request (refinement.enabled=False); using rigid-body poses"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check filtered poses exist (unless refinement was turned off)."""
        if not ctx.job_spec.refinement.enabled:
            return  # Nothing to refine; filtered poses feed clustering directly.

        filtered_dir = ctx.output_dir / "filtered_poses"
        pose_files = list(filtered_dir.glob("pose_*.pdb"))

        if not pose_files and not ctx.dry_run:
            raise ValueError("No filtered poses found for refinement")

    def run(self, ctx: ExecutionContext) -> None:
        """Run FlexPepDock refinement on filtered poses."""
        if ctx.dry_run:
            return

        # Opt-out: skip the (expensive) Rosetta stage entirely when the job
        # requested no refinement. Recorded so verify() treats it as a clean
        # skip and the report notes why no refined energies are present.
        if not ctx.job_spec.refinement.enabled:
            ctx.manifest.warnings.append(self.DISABLED_NOTE)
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
                # PyRosetta not installed, skip
                ctx.manifest.warnings.append(self.SKIP_WARNING)
                return

            # Surface the adapter's own warnings (notably decoy under-sampling)
            # rather than letting them pass silently.
            for warning in results.get("warnings", []):
                ctx.manifest.warnings.append(warning)

            # Record refined poses
            for refined_pose in results.get("refined_poses", []):
                ctx.manifest.add_artifact(
                    file_path=refined_pose["output_pdb"],
                    stage=self.name,
                    description=(
                        f"Refined pose {refined_pose['pose_index']} "
                        f"(Rosetta total_score={refined_pose['score']:.3f}, "
                        f"I_sc={refined_pose.get('interface_score')})"
                    ),
                    compute_hash=False,
                )

            # Persist the scores so the scoring and report stages can attribute
            # refined energies without re-running Rosetta.
            scores_file = flexpeptide_dir / "refinement_scores.json"
            scores_file.write_text(
                json.dumps(
                    {
                        "decoys_per_pose": results.get("decoys_per_pose"),
                        "best_score": results.get("best_score"),
                        "poses": [
                            {
                                "pose_index": r["pose_index"],
                                "refined_pdb": r["output_pdb"],
                                "total_score": r["score"],
                                "interface_score": r.get("interface_score"),
                                "interface_bsa": r.get("interface_bsa"),
                                "num_decoys": r.get("num_decoys"),
                                "all_decoy_scores": r.get("all_decoy_scores", []),
                            }
                            for r in results.get("refined_poses", [])
                        ],
                    },
                    indent=2,
                )
            )
            ctx.manifest.add_artifact(
                file_path=str(scores_file),
                stage=self.name,
                description="FlexPepDock refinement scores",
                compute_hash=False,
            )

        except Exception as e:
            raise RuntimeError(f"FlexPepDock refinement failed: {e}") from e

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify refined poses exist."""
        if ctx.dry_run:
            return

        # Refinement is skipped either because Rosetta is absent (SKIP_WARNING)
        # or because the job turned it off (DISABLED_NOTE). Either way the stage
        # recorded why, and producing no refined poses is expected. Without one
        # of those notes, no refined poses means the stage silently did nothing,
        # which must not be reported as success.
        if self.SKIP_WARNING in ctx.manifest.warnings or self.DISABLED_NOTE in ctx.manifest.warnings:
            return

        flexpeptide_dir = ctx.output_dir / "flexpeptide"
        refined_files = list(flexpeptide_dir.glob("pose_*_refined.pdb"))
        if not refined_files:
            raise ValueError(f"FlexPepDock reported success but produced no refined poses in " f"{flexpeptide_dir}")


class ScoringQCStage(StubStage):
    """Stage 8: Scoring & QC."""

    name = "scoring-qc"
    description = "Parse scores, compute consensus, QC checks"
    CONSENSUS_TYPE = "normalized_consensus"

    # Subset of PROJECT_PLAN consensus weights that are available from the
    # current pipeline outputs. They are renormalized over present metrics.
    METRIC_WEIGHTS = {
        "rosetta_total_score": 0.30,  # lower is better
        "interface_score": 0.25,  # lower is better
        "lightdock_score": 0.15,  # higher is better
    }

    @staticmethod
    def _robust_scale_to_unit(
        values: dict[str, float],
        *,
        higher_is_better: bool,
    ) -> tuple[dict[str, float], bool]:
        """
        Robustly normalize one metric into [0, 1], where higher is better.

        Uses median/MAD scaling then sigmoid mapping:
            z = (x - median) / (1.4826 * MAD + eps)
            s = sigmoid(z)  # or sigmoid(-z) when lower is better

        Returns:
            (normalized_values, was_constant_metric)
        """
        if not values:
            return {}, False

        ordered = sorted(values.values())
        n = len(ordered)
        median = ordered[n // 2] if n % 2 == 1 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0
        abs_dev = sorted(abs(v - median) for v in ordered)
        mad = abs_dev[n // 2] if n % 2 == 1 else (abs_dev[n // 2 - 1] + abs_dev[n // 2]) / 2.0
        denom = 1.4826 * mad

        if denom < 1e-12:
            return dict.fromkeys(values, 0.5), True

        normalized: dict[str, float] = {}
        sign = 1.0 if higher_is_better else -1.0
        for key, raw in values.items():
            z = sign * ((raw - median) / denom)
            z = max(-8.0, min(8.0, z))
            normalized[key] = 1.0 / (1.0 + math.exp(-z))
        return normalized, False

    def validate(self, ctx: ExecutionContext) -> None:
        """Check scoring prerequisites."""
        pass  # Flexible: scores may come from LightDock or FlexPepDock

    def run(self, ctx: ExecutionContext) -> None:  # noqa: C901 (single-stage scoring pipeline)
        """Parse and compute consensus scores."""
        if ctx.dry_run:
            return

        # Candidate poses: refined first, otherwise filtered rigid-body poses.
        refined_dir = ctx.output_dir / "flexpeptide"
        filtered_dir = ctx.output_dir / "filtered_poses"
        refined_poses = sorted(refined_dir.glob("pose_*_refined.pdb")) if refined_dir.exists() else []
        filtered_poses = sorted(filtered_dir.glob("pose_*.pdb")) if filtered_dir.exists() else []
        pose_files = refined_poses if refined_poses else filtered_poses
        if not pose_files:
            ctx.manifest.warnings.append("No poses available for scoring")
            return

        rosetta_by_name = _load_refinement_scores(refined_dir)
        lightdock_by_name = _load_lightdock_scores(filtered_dir)

        # Interface score is optional in refinement output, so load it directly.
        interface_by_name: dict[str, float] = {}
        scores_file = refined_dir / "refinement_scores.json"
        if scores_file.exists():
            try:
                data = json.loads(scores_file.read_text())
                for pose in data.get("poses", []):
                    refined_name = Path(pose.get("refined_pdb", "")).name
                    interface_score = pose.get("interface_score")
                    if refined_name and interface_score is not None:
                        interface_by_name[refined_name] = float(interface_score)
            except (json.JSONDecodeError, OSError, ValueError):
                ctx.manifest.warnings.append("Could not parse interface scores from refinement output")

        metric_values: dict[str, dict[str, float]] = {
            "rosetta_total_score": {},
            "interface_score": {},
            "lightdock_score": {},
        }

        # Build raw metric table keyed by pose file name.
        rows: dict[str, dict] = {}
        for pose in pose_files:
            pose_name = pose.name
            row = {
                "pose_name": pose_name,
                "pdb_path": str(pose),
                "metrics": {},
            }

            if pose_name in rosetta_by_name:
                value = rosetta_by_name[pose_name]
                row["metrics"]["rosetta_total_score"] = value
                metric_values["rosetta_total_score"][pose_name] = value

            if pose_name in interface_by_name:
                value = interface_by_name[pose_name]
                row["metrics"]["interface_score"] = value
                metric_values["interface_score"][pose_name] = value

            # Refined pose names are pose_000_refined.pdb; map back to filtered
            # pose_000.pdb when necessary.
            mapped_name = pose_name.replace("_refined", "")
            if pose_name in lightdock_by_name:
                value = lightdock_by_name[pose_name]
                row["metrics"]["lightdock_score"] = value
                metric_values["lightdock_score"][pose_name] = value
            elif mapped_name in lightdock_by_name:
                value = lightdock_by_name[mapped_name]
                row["metrics"]["lightdock_score"] = value
                metric_values["lightdock_score"][pose_name] = value

            rows[pose_name] = row

        normalized_metrics: dict[str, dict[str, float]] = {}
        constants: list[str] = []
        for metric, raw_values in metric_values.items():
            if not raw_values:
                continue
            higher_is_better = metric == "lightdock_score"
            normalized, was_constant = self._robust_scale_to_unit(
                raw_values,
                higher_is_better=higher_is_better,
            )
            normalized_metrics[metric] = normalized
            if was_constant:
                constants.append(metric)

        if constants:
            ctx.manifest.warnings.append(
                "Constant-valued score metric(s) mapped to neutral 0.5: " + ", ".join(sorted(constants))
            )

        # Compute renormalized weighted consensus.
        for pose_name, row in rows.items():
            present_metrics = [m for m in self.METRIC_WEIGHTS if pose_name in normalized_metrics.get(m, {})]
            weight_sum = sum(self.METRIC_WEIGHTS[m] for m in present_metrics)
            if weight_sum <= 0:
                row["consensus_score"] = None
                row["consensus_type"] = self.CONSENSUS_TYPE
                row["used_metrics"] = []
                continue

            consensus = 0.0
            for metric in present_metrics:
                weight = self.METRIC_WEIGHTS[metric] / weight_sum
                consensus += weight * normalized_metrics[metric][pose_name]

            row["normalized_metrics"] = {metric: normalized_metrics[metric][pose_name] for metric in present_metrics}
            row["consensus_score"] = consensus
            row["consensus_type"] = self.CONSENSUS_TYPE
            row["used_metrics"] = present_metrics

        scored_rows = [r for r in rows.values() if r.get("consensus_score") is not None]
        if not scored_rows:
            ctx.manifest.warnings.append("No usable score metrics for consensus ranking")
            return

        scored_rows.sort(key=lambda r: r["consensus_score"], reverse=True)

        scoring_dir = ctx.output_dir / "scoring"
        scoring_dir.mkdir(parents=True, exist_ok=True)

        audit_path = scoring_dir / "consensus_scores.json"
        audit = {
            "consensus_type": self.CONSENSUS_TYPE,
            "metric_weights": self.METRIC_WEIGHTS,
            "rows": scored_rows,
        }
        audit_path.write_text(json.dumps(audit, indent=2))
        ctx.manifest.add_artifact(
            file_path=str(audit_path),
            stage=self.name,
            description="Normalized consensus scoring audit",
            compute_hash=False,
        )

        csv_path = scoring_dir / "ranking_audit.csv"
        csv_lines = ["rank,pose_name,consensus_score,rosetta_total_score,interface_score,lightdock_score,used_metrics"]
        for rank, row in enumerate(scored_rows, 1):
            metrics = row.get("metrics", {})
            csv_lines.append(
                ",".join(
                    [
                        str(rank),
                        row["pose_name"],
                        f"{row['consensus_score']:.6f}",
                        str(metrics.get("rosetta_total_score", "")),
                        str(metrics.get("interface_score", "")),
                        str(metrics.get("lightdock_score", "")),
                        "|".join(row.get("used_metrics", [])),
                    ]
                )
            )
        csv_path.write_text("\n".join(csv_lines) + "\n")
        ctx.manifest.add_artifact(
            file_path=str(csv_path),
            stage=self.name,
            description="Consensus ranking audit table",
            compute_hash=False,
        )

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify scores were computed."""
        if ctx.dry_run:
            return
        scoring_dir = ctx.output_dir / "scoring"
        if not scoring_dir.exists():
            # No scoring is acceptable only when no poses were available.
            if not (ctx.output_dir / "filtered_poses").exists() and not (ctx.output_dir / "flexpeptide").exists():
                return
            if not any(
                "No usable score metrics" in w or "No poses available for scoring" in w for w in ctx.manifest.warnings
            ):
                raise ValueError("Scoring stage produced no output and no explicit warning")


class RMSDClusteringStage(StubStage):
    """Stage 9: RMSD clustering."""

    name = "rmsd-clustering"
    description = "Cluster refined poses by RMSD (Phase 4)"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check clustering prerequisites."""
        # Collect all available poses (filtered or refined)
        filtered_dir = ctx.output_dir / "filtered_poses"
        flexpeptide_dir = ctx.output_dir / "flexpeptide"

        filtered_poses = list(filtered_dir.glob("pose_*.pdb")) if filtered_dir.exists() else []
        refined_poses = list(flexpeptide_dir.glob("pose_*_refined.pdb")) if flexpeptide_dir.exists() else []

        all_poses = filtered_poses + refined_poses
        if not all_poses and not ctx.dry_run:
            raise ValueError("No poses found for clustering")

    def run(self, ctx: ExecutionContext) -> None:
        """Cluster poses by RMSD."""
        if ctx.dry_run:
            return

        # Collect all available poses
        filtered_dir = ctx.output_dir / "filtered_poses"
        flexpeptide_dir = ctx.output_dir / "flexpeptide"

        filtered_poses = list(filtered_dir.glob("pose_*.pdb")) if filtered_dir.exists() else []
        refined_poses = list(flexpeptide_dir.glob("pose_*_refined.pdb")) if flexpeptide_dir.exists() else []

        # Use refined poses if available, otherwise use filtered
        all_poses = refined_poses if refined_poses else filtered_poses
        all_poses = sorted(all_poses)

        if not all_poses:
            ctx.manifest.warnings.append("No poses for clustering")
            return

        # Compute RMSD on the peptide chain. The poses are receptor(A)+peptide(B)
        # complexes in a shared frame, so RMSDCalculator's default chain "B" is
        # what distinguishes binding modes.
        calc = RMSDCalculator()
        rmsd_matrix = calc.compute_pairwise_rmsd(all_poses, peptide_chain=RMSDCalculator.PEPTIDE_CHAIN_ID)

        # A pose whose peptide chain could not be read is a real problem: surface
        # it rather than letting it distort the clustering silently.
        if getattr(calc, "unreadable_poses", None):
            names = ", ".join(p.name for p in calc.unreadable_poses)
            ctx.manifest.warnings.append(
                f"Clustering could not read peptide chain '{RMSDCalculator.PEPTIDE_CHAIN_ID}' in: {names}"
            )

        # Cluster
        config = ctx.job_spec.clustering
        engine = ClusteringEngine()
        cluster_ids = engine.cluster_by_rmsd(
            rmsd_matrix,
            cutoff_angstrom=config.peptide_rmsd_cutoff_angstrom,
        )

        # Save clustering results
        clustering_dir = ctx.output_dir / "clustering"
        clustering_dir.mkdir(parents=True, exist_ok=True)

        # Save cluster assignments as JSON
        cluster_data = {
            "num_poses": len(all_poses),
            "num_clusters": int(len(set(cluster_ids))),
            "assignments": [
                {"pose_id": i, "pdb_path": str(p), "cluster_id": int(cid)}
                for i, (p, cid) in enumerate(zip(all_poses, cluster_ids, strict=False))
            ],
        }

        import json

        cluster_file = clustering_dir / "clusters.json"
        with open(cluster_file, "w") as f:
            json.dump(cluster_data, f, indent=2)

        ctx.manifest.add_artifact(
            file_path=str(cluster_file),
            stage=self.name,
            description="Cluster assignments",
            compute_hash=False,
        )

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify clustering was performed."""
        if ctx.dry_run:
            return

        clustering_dir = ctx.output_dir / "clustering"
        if not (clustering_dir / "clusters.json").exists():
            # Non-fatal: allow graceful degradation
            pass


def _load_refinement_scores(flexpeptide_dir: Path) -> dict:
    """
    Map each refined pose's file name to its Rosetta ``total_score``.

    Keyed by file name because that is unique per pose and stable across the
    relative/absolute path spellings the upstream stages use. Returns an empty
    map when refinement was skipped or produced no scores, in which case
    callers fall back to ordering poses without energies.
    """
    scores_file = flexpeptide_dir / "refinement_scores.json"
    if not scores_file.exists():
        return {}
    try:
        data = json.loads(scores_file.read_text())
    except (json.JSONDecodeError, OSError):
        return {}

    result: dict = {}
    for pose in data.get("poses", []):
        refined = pose.get("refined_pdb")
        score = pose.get("total_score")
        if refined is not None and score is not None:
            result[Path(refined).name] = float(score)
    return result


def _load_lightdock_scores(filtered_dir: Path) -> dict:
    """
    Map each filtered pose's file name to its LightDock rigid-body score.

    Written by PoseFilteringStage as filtered_poses/scores.json, because the
    filtering step renames the engine's pose files and the score would otherwise
    be lost. Empty when the file is absent (e.g. an old run).
    """
    scores_file = filtered_dir / "scores.json"
    if not scores_file.exists():
        return {}
    try:
        data = json.loads(scores_file.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    result: dict = {}
    for name, info in data.items():
        score = info.get("lightdock_score") if isinstance(info, dict) else None
        if score is not None:
            result[name] = float(score)
    return result


# Score-type labels carried through selection and into the report, so a
# rigid-body LightDock score is never silently presented as a refined one.
SCORE_TYPE_FLEXPEPDOCK = "flexpepdock_total_score"  # Rosetta REU, lower is better
SCORE_TYPE_LIGHTDOCK = "lightdock_rigid_body"  # DFIRE-based, HIGHER is better
SCORE_TYPE_CONSENSUS = "normalized_consensus"  # [0,1], HIGHER is better


def _load_consensus_scores(scoring_dir: Path) -> dict:
    """
    Map each pose file name to its normalized consensus score.

    Produced by ScoringQCStage in scoring/consensus_scores.json.
    """
    scores_file = scoring_dir / "consensus_scores.json"
    if not scores_file.exists():
        return {}
    try:
        data = json.loads(scores_file.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    result: dict = {}
    for row in data.get("rows", []):
        pose_name = row.get("pose_name")
        score = row.get("consensus_score")
        if pose_name and score is not None:
            result[pose_name] = float(score)
    return result


def _selection_sort_value(score: Optional[float], score_type: Optional[str]) -> float:
    """
    Ordering value so the best pose sorts first, regardless of score convention.

    FlexPepDock total_score is better when lower (more negative); LightDock's
    score is better when higher. Negating the LightDock score lets a single
    ascending sort rank both correctly. Unscored poses sort last.
    """
    if score is None:
        return float("inf")
    if score_type == SCORE_TYPE_LIGHTDOCK:
        return -score
    return score


class Top9SelectionStage(StubStage):
    """Stage 10: Top 9 selection."""

    name = "top-9-selection"
    description = "Select diverse representatives from clusters"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check selection prerequisites."""
        clustering_dir = ctx.output_dir / "clustering"
        if not (clustering_dir / "clusters.json").exists() and not ctx.dry_run:
            # Try to build clusters if not already done
            # (graceful fallback to unfiltered selection)
            pass

    def run(self, ctx: ExecutionContext) -> None:  # noqa: C901 (cohesive selection+fallback flow)
        """Select top N representative poses."""
        if ctx.dry_run:
            return

        clustering_dir = ctx.output_dir / "clustering"
        cluster_file = clustering_dir / "clusters.json"
        flexpeptide_dir = ctx.output_dir / "flexpeptide"
        filtered_dir = ctx.output_dir / "filtered_poses"
        scoring_dir = ctx.output_dir / "scoring"

        # Join each candidate pose to a real score. Prefer the FlexPepDock refined
        # energy; when refinement was skipped, fall back to the rigid-body
        # LightDock score so the report is never blank -- labelled by type so a
        # LightDock score is never mistaken for a refined one (they use opposite
        # better-is conventions and different scales).
        refinement_by_name = _load_refinement_scores(flexpeptide_dir)
        lightdock_by_name = _load_lightdock_scores(filtered_dir)
        consensus_by_name = _load_consensus_scores(scoring_dir)

        def resolve_score(pdb_path) -> tuple[Optional[float], Optional[str]]:
            name = Path(pdb_path).name
            if name in refinement_by_name:
                return refinement_by_name[name], SCORE_TYPE_FLEXPEPDOCK
            if name in lightdock_by_name:
                return lightdock_by_name[name], SCORE_TYPE_LIGHTDOCK
            return None, None

        def rank_key(pdb_path) -> float:
            name = Path(pdb_path).name
            consensus = consensus_by_name.get(name)
            if consensus is not None:
                # Consensus is "higher is better"; keep ascending sort contract.
                return -consensus
            raw_score, raw_type = resolve_score(pdb_path)
            return _selection_sort_value(raw_score, raw_type)

        def sort_key(pdb_path) -> float:
            return rank_key(pdb_path)

        top_n = ctx.job_spec.output.top_complexes
        num_clusters = 0

        if not cluster_file.exists():
            ctx.manifest.warnings.append("No clustering data; selecting top poses by score")
            # Fallback: rank every available pose by score directly.
            all_poses: list[Path] = []
            if flexpeptide_dir.exists():
                all_poses.extend(flexpeptide_dir.glob("pose_*_refined.pdb"))
            if not all_poses and filtered_dir.exists():
                all_poses.extend(filtered_dir.glob("pose_*.pdb"))

            ranked = sorted(all_poses, key=sort_key)
            selected = []
            for p in ranked[:top_n]:
                score, score_type = resolve_score(p)
                selected.append(
                    {
                        "pdb_path": str(p),
                        "score": score,
                        "score_type": score_type,
                        "cluster_id": None,
                        "ranking_score": consensus_by_name.get(Path(p).name),
                        "ranking_score_type": SCORE_TYPE_CONSENSUS if Path(p).name in consensus_by_name else None,
                    }
                )
        else:
            with open(cluster_file, "r") as f:
                cluster_data = json.load(f)

            assignments = cluster_data["assignments"]
            num_clusters = int(cluster_data.get("num_clusters", 0)) or len({a["cluster_id"] for a in assignments})

            cluster_map: dict = {}
            for assign in assignments:
                cluster_map.setdefault(assign["cluster_id"], []).append(assign)

            # One representative per cluster: the best-scoring pose in it, so each
            # reported binding mode is shown by its best decoy rather than by
            # whichever pose happened to be listed first.
            representatives = []
            for cid, members in cluster_map.items():
                best = min(members, key=lambda a: sort_key(a["pdb_path"]))
                score, score_type = resolve_score(best["pdb_path"])
                representatives.append(
                    {
                        "pdb_path": best["pdb_path"],
                        "cluster_id": int(cid),
                        "score": score,
                        "score_type": score_type,
                        "ranking_score": consensus_by_name.get(Path(best["pdb_path"]).name),
                        "ranking_score_type": (
                            SCORE_TYPE_CONSENSUS if Path(best["pdb_path"]).name in consensus_by_name else None
                        ),
                    }
                )

            # Rank the representatives so rank 1 is the best binding mode overall,
            # then keep the top N.
            representatives.sort(key=lambda r: _selection_sort_value(r["score"], r.get("score_type")))
            representatives.sort(
                key=lambda r: (
                    -r["ranking_score"] if r.get("ranking_score") is not None else float("inf"),
                    _selection_sort_value(r["score"], r.get("score_type")),
                )
            )
            selected = representatives[:top_n]

        # Assign ranks after the final ordering is fixed.
        for rank, item in enumerate(selected, 1):
            item["rank"] = rank

        # Save top-N list
        selection_dir = ctx.output_dir / "top_selection"
        selection_dir.mkdir(parents=True, exist_ok=True)

        selection_data = {
            "num_selected": len(selected),
            "top_complexes": top_n,
            "num_clusters": num_clusters,
            "selected_poses": [
                {
                    "rank": item["rank"],
                    "pdb_path": item["pdb_path"],
                    "score": item["score"],
                    "score_type": item.get("score_type"),
                    "ranking_score": item.get("ranking_score"),
                    "ranking_score_type": item.get("ranking_score_type"),
                    "cluster_id": item["cluster_id"],
                }
                for item in selected
            ],
        }

        selection_file = selection_dir / "top_selection.json"
        with open(selection_file, "w") as f:
            json.dump(selection_data, f, indent=2)

        ctx.manifest.add_artifact(
            file_path=str(selection_file),
            stage=self.name,
            description="Top N selected poses",
            compute_hash=False,
        )

        # Copy selected poses to output directory
        output_poses_dir = selection_dir / "poses"
        output_poses_dir.mkdir(parents=True, exist_ok=True)

        for item in selection_data["selected_poses"]:
            pose_pdb = Path(item["pdb_path"])
            rank = item["rank"]
            if pose_pdb.exists():
                output_pdb = output_poses_dir / f"top_{rank:02d}.pdb"
                with open(pose_pdb, "r") as src:
                    with open(output_pdb, "w") as dst:
                        dst.write(src.read())

                ctx.manifest.add_artifact(
                    file_path=str(output_pdb),
                    stage=self.name,
                    description=f"Top {rank} complex",
                    compute_hash=False,
                )

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify top poses were selected."""
        if ctx.dry_run:
            return

        selection_dir = ctx.output_dir / "top_selection"
        if not (selection_dir / "top_selection.json").exists():
            # Non-fatal
            pass


class ReportStage(StubStage):
    """Stage 11: Report generation."""

    name = "report"
    description = "Generate PDB + CSV + JSON output"

    def validate(self, ctx: ExecutionContext) -> None:
        """Check report prerequisites."""
        # Reports may have poses at any stage (optional check)
        pass

    def run(self, ctx: ExecutionContext) -> None:
        """Generate final report."""
        if ctx.dry_run:
            return

        import json

        # Collect top-selected poses from top_selection stage
        selection_dir = ctx.output_dir / "top_selection"
        selection_file = selection_dir / "top_selection.json"

        if not selection_file.exists():
            ctx.manifest.warnings.append("No top selection data for report")
            return

        with open(selection_file, "r") as f:
            selection_data = json.load(f)

        # Carry the real score, its type, and the cluster id through to the
        # report. A pose without a score is written as blank rather than a
        # fabricated 0.0; the score_type column says whether a present score is a
        # FlexPepDock refined energy or a rigid-body LightDock score.
        pose_selections = [
            {
                "rank": item["rank"],
                "pdb_path": item["pdb_path"],
                "score": item["score"] if item.get("score") is not None else "",
                "score_type": item.get("score_type") or "",
                "cluster_id": item["cluster_id"] if item.get("cluster_id") is not None else "",
            }
            for item in selection_data.get("selected_poses", [])
        ]

        # One score type for the whole run (all poses share it), for the summary.
        score_types = {s["score_type"] for s in pose_selections if s["score_type"]}
        run_score_type = score_types.pop() if len(score_types) == 1 else (",".join(sorted(score_types)) or "none")

        # Generate report
        try:
            reporter = ReportGenerator(ctx.output_dir)

            # Generate CSV with ranked poses
            csv_path = reporter.generate_ranked_poses_csv(pose_selections)
            ctx.manifest.add_artifact(
                file_path=str(csv_path),
                stage=self.name,
                description="Ranked poses CSV",
                compute_hash=False,
            )

            # Copy top poses to report directory
            pose_paths = reporter.copy_top_poses(pose_selections)
            for pose_pdb in pose_paths:
                ctx.manifest.add_artifact(
                    file_path=str(pose_pdb),
                    stage=self.name,
                    description="Reported pose",
                    compute_hash=False,
                )

            # Generate summary JSON
            summary_path = reporter.generate_summary_json(
                job_id=ctx.job_spec.job_id,
                num_poses_total=selection_data.get("num_selected", 0),
                num_poses_selected=len(pose_paths),
                num_clusters=selection_data.get("num_clusters", 0),
                score_type=run_score_type,
                refinement_enabled=ctx.job_spec.refinement.enabled,
            )
            ctx.manifest.add_artifact(
                file_path=str(summary_path),
                stage=self.name,
                description="Report summary",
                compute_hash=False,
            )

        except Exception as e:
            raise RuntimeError(f"Report generation failed: {e}") from e

    def verify(self, ctx: ExecutionContext) -> None:
        """Verify report was generated."""
        if ctx.dry_run:
            return

        report_dir = ctx.output_dir / "report"
        # At least summary.json should exist
        if not (report_dir / "summary.json").exists():
            # Non-fatal: allow graceful degradation
            pass


def build_default_dag() -> PipelineDAG:
    """
    Build default pipeline DAG with 12 stages.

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
    dag.add_stage(LightDockComplexExportStage())
    dag.add_stage(FlexPepDockStage())
    dag.add_stage(ScoringQCStage())
    dag.add_stage(RMSDClusteringStage())
    dag.add_stage(Top9SelectionStage())
    dag.add_stage(ReportStage())

    return dag
