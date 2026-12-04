"""
Command-line interface for protein-peptide docking pipeline.

Design: Single entry point with subcommands:
  - validate: Check input job specification
  - run: Execute docking pipeline
  - dry-run: Preview DAG without external tools
"""

import argparse
import hashlib
import json
import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

from peptide_docking import __version__
from peptide_docking.dag import ExecutionContext, build_default_dag
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import JobRequest

logger = logging.getLogger(__name__)


def setup_logging(level: str = "INFO") -> None:
    """Configure logging for all modules."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate job specification without running docking."""
    spec_path = Path(args.spec)

    if not spec_path.exists():
        logger.error(f"Spec file not found: {spec_path}")
        return 1

    try:
        with open(spec_path, "r") as f:
            spec_dict = json.load(f)
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON: {e}")
        return 1

    try:
        job = JobRequest(**spec_dict)
        logger.info(f"✓ Job spec valid: {job.job_id}")
        logger.info(
            f"  Receptor: chain={job.receptor.chain}, source={job.receptor.source}"
        )
        peptide_len = len(job.peptide.sequence) if job.peptide.sequence else 0
        logger.info(f"  Peptide: chain={job.peptide.chain}, length={peptide_len}")
        if job.binding_site_residues:
            logger.info(
                f"  Binding site: {len(job.binding_site_residues)} residues"
            )
        return 0
    except Exception as e:
        logger.error(f"Invalid job spec: {e}")
        return 1


def cmd_dryrun(args: argparse.Namespace) -> int:
    """Preview execution DAG without calling external tools."""
    spec_path = Path(args.spec)

    if not spec_path.exists():
        logger.error(f"Spec file not found: {spec_path}")
        return 1

    try:
        with open(spec_path, "r") as f:
            spec_dict = json.load(f)
        job = JobRequest(**spec_dict)
    except Exception as e:
        logger.error(f"Failed to load job: {e}")
        return 1

    # Create manifest
    input_hash = hashlib.sha256(
        json.dumps(spec_dict, sort_keys=True).encode()
    ).hexdigest()
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).parent.parent.parent,
            text=True,
        ).strip()
    except Exception:
        git_commit = "unknown"

    manifest = ManifestRecord(
        job_id=job.job_id,
        created_at=datetime.utcnow(),
        input_hash=input_hash,
        git_commit=git_commit,
    )

    # Create execution context
    working_dir = Path.cwd() / ".peptide_docking" / job.job_id
    output_dir = Path.cwd() / "results" / job.job_id
    ctx = ExecutionContext(
        job_spec=job,
        working_dir=working_dir,
        output_dir=output_dir,
        manifest=manifest,
        dry_run=True,
    )

    # Build and execute DAG in dry-run mode
    dag = build_default_dag()
    logger.info("DAG Preview (dry-run mode):")
    logger.info(f"Job: {job.job_id}")
    logger.info(f"Stages ({len(dag.stages)}):")

    for i, stage in enumerate(dag.stages, 1):
        logger.info(f"  {i:2d}. {stage.name:20s} [{stage.description}]")

    logger.info("\nRunning dry-run validation...")
    try:
        dag.dry_run(ctx)
        logger.info("\n✓ Dry-run validation complete")
        logger.info(f"All {len(dag.stages)} stages validated")

        # Save manifest
        manifest_path = output_dir / "manifest-dryrun.json"
        manifest.output_directory = str(output_dir)
        manifest.save(manifest_path)
        logger.info(f"Manifest saved: {manifest_path}")
        return 0

    except Exception as e:
        logger.error(f"Dry-run failed: {e}")
        return 1


def cmd_run(args: argparse.Namespace) -> int:
    """Execute the full docking pipeline (Phase 1+ not yet implemented)."""
    spec_path = Path(args.spec)
    output_dir = Path(args.out)

    if not spec_path.exists():
        logger.error(f"Spec file not found: {spec_path}")
        return 1

    try:
        with open(spec_path, "r") as f:
            spec_dict = json.load(f)
        job = JobRequest(**spec_dict)
    except Exception as e:
        logger.error(f"Failed to load job: {e}")
        return 1

    # Create manifest
    input_hash = hashlib.sha256(json.dumps(spec_dict, sort_keys=True).encode()).hexdigest()
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent.parent.parent, text=True
        ).strip()
    except Exception:
        git_commit = "unknown"

    manifest = ManifestRecord(
        job_id=job.job_id,
        created_at=datetime.utcnow(),
        input_hash=input_hash,
        git_commit=git_commit,
    )

    # Create execution context
    working_dir = output_dir / ".working"
    ctx = ExecutionContext(
        job_spec=job,
        working_dir=working_dir,
        output_dir=output_dir,
        manifest=manifest,
        dry_run=False,
    )

    logger.info(f"Starting docking pipeline for {job.job_id}")
    logger.info(f"Output directory: {output_dir}")

    # Build and execute DAG
    dag = build_default_dag()
    try:
        dag.run(ctx, continue_on_error=False)
        manifest.completed_at = datetime.utcnow()

        # Save manifest
        manifest_path = output_dir / "manifest.json"
        manifest.output_directory = str(output_dir)
        manifest.save(manifest_path)
        logger.info(f"\n✓ Pipeline completed successfully")
        logger.info(f"Manifest saved: {manifest_path}")
        return 0

    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        manifest.errors.append(str(e))

        # Save failure manifest
        manifest_path = output_dir / "manifest.json"
        manifest.output_directory = str(output_dir)
        manifest.save(manifest_path)
        return 1


def main() -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="peptide-dock",
        description="Automated protein-peptide docking with LightDock + FlexPepDock",
    )
    
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging level (default: INFO)",
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Subcommand to run")
    subparsers.required = True
    
    # validate subcommand
    parser_validate = subparsers.add_parser("validate", help="Validate job specification")
    parser_validate.add_argument("--spec", type=str, required=True, help="Path to job spec JSON")
    parser_validate.set_defaults(func=cmd_validate)
    
    # dry-run subcommand
    parser_dryrun = subparsers.add_parser("dry-run", help="Preview pipeline DAG")
    parser_dryrun.add_argument("--spec", type=str, required=True, help="Path to job spec JSON")
    parser_dryrun.set_defaults(func=cmd_dryrun)
    
    # run subcommand (Phase 1+)
    parser_run = subparsers.add_parser("run", help="Execute full docking pipeline")
    parser_run.add_argument("--spec", type=str, required=True, help="Path to job spec JSON")
    parser_run.add_argument("--out", type=str, required=True, help="Output directory")
    parser_run.set_defaults(func=cmd_run)
    
    args = parser.parse_args()
    setup_logging(args.log_level)
    
    func: Callable[[argparse.Namespace], int] = args.func
    return func(args)


if __name__ == "__main__":
    sys.exit(main())
