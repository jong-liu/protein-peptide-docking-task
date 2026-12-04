"""
Command-line interface for protein-peptide docking pipeline.

Design: Single entry point with subcommands:
  - validate: Check input job specification
  - run: Execute docking pipeline
  - dry-run: Preview DAG without external tools
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Callable

from peptide_docking import __version__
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
    
    logger.info("DAG Preview (dry-run mode):")
    logger.info(f"Job: {job.job_id}")
    logger.info("Stages:")
    logger.info("  1. Input validation   [OK in this preview]")
    logger.info("  2. Receptor prep      [Would run PDBFixer/Biopython]")
    logger.info("  3. Peptide prep       [Would generate conformers or validate PDB]")
    logger.info("  4. Constraint gen     [Would parse binding-site residues]")
    logger.info("  5. LightDock          [Would run docking in subprocess]")
    logger.info("  6. Pose filtering     [Would rank and filter poses]")
    logger.info("  7. FlexPepDock        [Would run refinement for top poses]")
    logger.info("  8. Scoring & QC       [Would parse scores and compute consensus]")
    logger.info("  9. RMSD clustering    [Would cluster refined poses]")
    logger.info("  10. Top 9 selection   [Would select diverse representatives]")
    logger.info("  11. Report            [Would generate PDB + CSV + JSON output]")
    logger.info("\nTo actually run: peptide-dock run --spec <spec.json> --out <output_dir>")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Execute the full docking pipeline (Phase 1+ not yet implemented)."""
    logger.error("Run command not yet implemented; use --dry-run to preview.")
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
