"""
FlexPepDock refinement adapter backed by Rosetta (PyRosetta).

Refinement runs out-of-process
------------------------------
PyRosetta cannot share a virtualenv with the LightDock engine (PyRosetta needs
``numpy>=2``, LightDock is pinned to ``numpy<2``) and ``pyrosetta.init()``
installs one-shot global process state. Refinement is therefore driven by
``scripts/flexpepdock_refine.py``, executed with the interpreter of a dedicated
PyRosetta environment. This module locates that interpreter, invokes the driver
once per protocol step and parses the structured JSON it writes.

Protocol, per the Rosetta FlexPepDock documentation
---------------------------------------------------
1. **Prepack** (``-flexpep_prepack``): side chains of each monomer optimised
   separately. "Unless you know what you are doing, we strongly recommend
   pre-packing."
2. **Refine** (``-pep_refine -ex1 -ex2aro -use_input_sc``): high-resolution
   refinement of the coarse complex produced by LightDock. ``-lowres_preoptimize``
   is added when the starting model is coarse.

Models are ranked by ``total_score`` (lower is better), which is the model-score
column the documentation ranks refinement output by. ``I_sc`` (interface score)
is recorded alongside it as the interface metric.

Input requirements
------------------
FlexPepDock identifies the binding partners **by chain**: ``-receptor_chain``
defaults to the first chain and ``-peptide_chain`` to the second. A complex
with both partners in one chain gives it no peptide to refine, so inputs are
validated (and repaired where possible) before the protocol runs.

Decoy counts
------------
The documentation recommends "at least 200" models per input for refinement.
``RefinementConfig.decoys_per_pose`` defaults to 1, which is enough to exercise
the pipeline but is *not* a production-quality refinement; the shortfall is
reported in the result so callers can surface it rather than it passing
silently.
"""

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from peptide_docking.pdb_utils import PDBFormatError, chain_ids, count_atoms, normalize_complex
from peptide_docking.schema import RefinementConfig

# Driver script executed inside the PyRosetta environment.
DRIVER_SCRIPT = "flexpepdock_refine.py"

# Chain ids the pipeline assigns to the two partners in a published complex.
RECEPTOR_CHAIN_ID = "A"
PEPTIDE_CHAIN_ID = "B"

# Decoys per pose that the Rosetta documentation considers adequate for
# refinement. Below this the run is reported as under-sampled.
RECOMMENDED_DECOYS_PER_POSE = 200

# Rosetta needs roughly 3 CPU-minutes per refinement decoy on a real complex.
# Allow generous headroom so a legitimate long run is not killed, while still
# bounding a hung process.
_TIMEOUT_BASE_SECONDS = 1800
_TIMEOUT_PER_DECOY_SECONDS = 900


class FlexPepDockError(Exception):
    """Base exception for FlexPepDock errors."""

    pass


def _repo_root() -> Path:
    """Repository root, derived from this file's location."""
    return Path(__file__).resolve().parents[3]


def find_rosetta_python() -> Optional[Path]:
    """
    Locate a Python interpreter that can import ``pyrosetta``.

    Resolution order:

    1. ``$PYROSETTA_PYTHON`` -- explicit override (path to the interpreter).
    2. ``<repo>/.venv-rosetta/bin/python`` -- the environment this project
       creates for Rosetta.
    3. The interpreter running this code, if ``pyrosetta`` is importable there.

    Returns ``None`` when no interpreter has PyRosetta available, which is the
    signal that refinement must be skipped rather than faked.
    """
    candidates: list[Path] = []

    override = os.environ.get("PYROSETTA_PYTHON")
    if override:
        candidates.append(Path(override))

    candidates.append(_repo_root() / ".venv-rosetta" / "bin" / "python")

    import sys

    candidates.append(Path(sys.executable))

    for candidate in candidates:
        if not candidate.is_file():
            continue
        if _can_import_pyrosetta(candidate):
            return candidate
    return None


def _can_import_pyrosetta(interpreter: Path) -> bool:
    """Check that ``interpreter`` can import pyrosetta."""
    try:
        result = subprocess.run(
            [str(interpreter), "-c", "import pyrosetta"],
            capture_output=True,
            timeout=300,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_driver_script() -> Optional[Path]:
    """Locate the PyRosetta driver script shipped with this repository."""
    script = _repo_root() / "scripts" / DRIVER_SCRIPT
    return script if script.is_file() else None


class FlexPepDockRunner:
    """Runs Rosetta FlexPepDock prepacking and refinement on docked complexes."""

    def __init__(
        self,
        receptor_pdb: Path,
        peptide_pdb: Path,
        config: RefinementConfig,
        working_dir: Path,
    ):
        """
        Initialize the runner.

        Args:
            receptor_pdb: Prepared receptor PDB (used to validate/repair the
                chain split of an input complex).
            peptide_pdb: Prepared peptide PDB.
            config: RefinementConfig with decoys_per_pose, max_workers.
            working_dir: Working directory for FlexPepDock outputs.

        Raises:
            FlexPepDockError: If validation fails.
        """
        self.receptor_pdb = Path(receptor_pdb)
        self.peptide_pdb = Path(peptide_pdb)
        self.config = config
        self.working_dir = Path(working_dir)

        if not self.receptor_pdb.exists():
            raise FlexPepDockError(f"Receptor PDB not found: {self.receptor_pdb}")
        if not self.peptide_pdb.exists():
            raise FlexPepDockError(f"Peptide PDB not found: {self.peptide_pdb}")
        if config.decoys_per_pose < 1:
            raise FlexPepDockError("Decoys per pose must be >= 1")

        self.working_dir.mkdir(parents=True, exist_ok=True)

        self._interpreter: Optional[Path] = None
        self._driver: Optional[Path] = None
        self.warnings: list[str] = []

    # -- environment ------------------------------------------------------

    def _check_rosetta_installed(self) -> bool:
        """
        Report whether a usable Rosetta/PyRosetta installation is present.

        Both the interpreter and the driver script must be available; either
        one missing means refinement cannot run.
        """
        self._interpreter = find_rosetta_python()
        self._driver = find_driver_script()
        return self._interpreter is not None and self._driver is not None

    def _require_environment(self) -> None:
        if self._interpreter is None or self._driver is None:
            if not self._check_rosetta_installed():
                raise FlexPepDockError(
                    "PyRosetta is not available. Expected an interpreter at "
                    f"{_repo_root() / '.venv-rosetta' / 'bin' / 'python'} or in "
                    "$PYROSETTA_PYTHON, and the driver at "
                    f"{_repo_root() / 'scripts' / DRIVER_SCRIPT}.\n"
                    "  Install with: uv venv --python 3.12 .venv-rosetta && "
                    ".venv-rosetta/bin/python -m pip install pyrosetta --find-links "
                    "https://west.rosettacommons.org/pyrosetta/quarterly/"
                    "release.cxx11thread.serialization\n"
                    "  PyRosetta is free for academic/non-profit use; commercial use "
                    "requires a licence from University of Washington CoMotion."
                )

    # -- input preparation ------------------------------------------------

    def prepare_complex(self, input_pdb: Path, pose_index: int) -> Path:
        """
        Ensure a docked complex is a valid two-chain PDB file.

        Complexes published by the LightDock adapter already satisfy this. A
        single-chain complex (e.g. raw ``lgd_top.py`` output) is repaired here
        using the prepared receptor's atom count as the split point.

        Returns the path to a complex suitable for FlexPepDock.
        """
        chains = chain_ids(input_pdb)
        if len(chains) >= 2:
            return input_pdb

        repaired = self.working_dir / f"pose_{pose_index:03d}_twochain.pdb"
        try:
            normalize_complex(
                input_pdb,
                repaired,
                receptor_atom_count=count_atoms(self.receptor_pdb),
                receptor_chain=RECEPTOR_CHAIN_ID,
                peptide_chain=PEPTIDE_CHAIN_ID,
            )
        except PDBFormatError as exc:
            raise FlexPepDockError(
                f"Complex {input_pdb} has a single chain ({chains}) and could not be "
                f"split into receptor and peptide: {exc}. FlexPepDock selects the "
                "peptide by chain, so it cannot refine a one-chain complex."
            ) from exc

        self.warnings.append(
            f"Pose {pose_index} arrived as a single chain and was split into "
            f"{RECEPTOR_CHAIN_ID}/{PEPTIDE_CHAIN_ID} before refinement"
        )
        return repaired

    # -- driver invocation ------------------------------------------------

    def _run_driver(
        self,
        input_pdb: Path,
        mode: str,
        prefix: str,
        nstruct: int = 1,
        lowres_preoptimize: bool = False,
    ) -> dict:
        """Invoke the PyRosetta driver once and return its parsed JSON result."""
        self._require_environment()

        json_out = self.working_dir / f"{prefix}_{mode}.json"
        args = [
            str(self._interpreter),
            str(self._driver),
            "--input",
            str(input_pdb.resolve()),
            "--out-dir",
            str(self.working_dir.resolve()),
            "--json-out",
            str(json_out.resolve()),
            "--mode",
            mode,
            "--nstruct",
            str(nstruct),
            "--receptor-chain",
            RECEPTOR_CHAIN_ID,
            "--peptide-chain",
            PEPTIDE_CHAIN_ID,
            "--prefix",
            prefix,
        ]
        if lowres_preoptimize:
            args.append("--lowres-preoptimize")

        timeout = _TIMEOUT_BASE_SECONDS + _TIMEOUT_PER_DECOY_SECONDS * max(1, nstruct)

        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise FlexPepDockError(
                f"FlexPepDock {mode} timed out after {timeout}s for {input_pdb.name}"
            ) from exc

        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "").strip().splitlines()[-20:]
            raise FlexPepDockError(
                f"FlexPepDock {mode} failed for {input_pdb.name} "
                f"(exit {result.returncode}):\n" + "\n".join(tail)
            )

        if not json_out.is_file():
            raise FlexPepDockError(
                f"FlexPepDock {mode} reported success but wrote no result JSON at {json_out}"
            )

        try:
            return json.loads(json_out.read_text())
        except json.JSONDecodeError as exc:
            raise FlexPepDockError(f"Unreadable FlexPepDock result {json_out}: {exc}") from exc

    # -- refinement -------------------------------------------------------

    def refine_pose(self, input_pdb: Path, pose_index: int) -> dict:
        """
        Prepack and refine a single docked complex.

        Args:
            input_pdb: Input complex PDB (receptor + peptide).
            pose_index: Index used for output naming.

        Returns:
            Dict describing the refined pose: ``output_pdb``, ``score``
            (Rosetta total_score, lower is better), ``interface_score``
            (``I_sc``), the per-decoy breakdown and the starting score.

        Raises:
            FlexPepDockError: If refinement fails.
        """
        input_pdb = Path(input_pdb)
        if not input_pdb.exists():
            raise FlexPepDockError(f"Input pose not found: {input_pdb}")

        prefix = f"pose_{pose_index:03d}"
        complex_pdb = self.prepare_complex(input_pdb, pose_index)

        prepack = self._run_driver(complex_pdb, mode="prepack", prefix=prefix)
        prepacked_pdb = Path(prepack["best"]["pdb"])

        refine = self._run_driver(
            prepacked_pdb,
            mode="refine",
            prefix=prefix,
            nstruct=self.config.decoys_per_pose,
            # LightDock output is a coarse rigid-body model, which is exactly
            # the case the documentation suggests centroid pre-optimisation for.
            lowres_preoptimize=True,
        )

        best = refine["best"]
        refined_pdb = self.working_dir / f"{prefix}_refined.pdb"
        shutil.copyfile(best["pdb"], refined_pdb)

        return {
            "pose_index": pose_index,
            "input_pdb": str(input_pdb),
            "output_pdb": str(refined_pdb),
            "score": best["total_score"],
            "interface_score": best.get("I_sc"),
            "interface_bsa": best.get("I_bsa"),
            "interface_packing": best.get("I_pack"),
            "prepacked_score": prepack["best"]["total_score"],
            "decoys": refine["decoys"],
            "num_decoys": refine["nstruct"],
            "best_decoy_index": best["decoy_index"],
            "all_decoy_scores": [d["total_score"] for d in refine["decoys"]],
        }

    def run_refinement_pipeline(self, input_poses: list[Path]) -> list[dict]:
        """
        Refine multiple poses, up to ``config.max_workers`` concurrently.

        Each pose is refined in its own subprocess, so concurrency is bounded
        by a thread pool dispatching those processes.

        Raises:
            FlexPepDockError: If any pose fails to refine.
        """
        poses = [Path(p) for p in input_poses]
        for pose in poses:
            if not pose.exists():
                raise FlexPepDockError(f"Input pose not found: {pose}")
        if not poses:
            return []

        workers = max(1, min(self.config.max_workers, len(poses)))
        results: list[dict] = []

        if workers == 1:
            for index, pose in enumerate(poses, start=1):
                results.append(self.refine_pose(pose, index))
            return results

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(self.refine_pose, pose, index): index
                for index, pose in enumerate(poses, start=1)
            }
            for future in futures:
                results.append(future.result())

        results.sort(key=lambda r: r["pose_index"])
        return results


class ScoreParser:
    """Parse and combine FlexPepDock scores."""

    @staticmethod
    def parse_score_file(score_file: Path) -> dict:
        """
        Parse a FlexPepDock result file.

        The PyRosetta driver writes JSON rather than Rosetta's ``.fasc``/
        ``score.sc`` tables, so this reads that JSON and returns the decoy
        scores it holds.

        Returns:
            Dict with ``file``, ``scores`` (per-decoy total_score, ascending),
            ``best_score`` and ``count``. A missing file yields an empty
            result rather than raising, matching the previous contract.

        Raises:
            FlexPepDockError: If the file exists but cannot be parsed.
        """
        score_file = Path(score_file)
        if not score_file.exists():
            return {"file": str(score_file), "scores": [], "best_score": None, "count": 0}

        try:
            payload = json.loads(score_file.read_text())
        except json.JSONDecodeError as exc:
            raise FlexPepDockError(f"Failed to parse score file {score_file}: {exc}") from exc

        decoys = payload.get("decoys", [])
        scores = sorted(float(d["total_score"]) for d in decoys if "total_score" in d)

        return {
            "file": str(score_file),
            "scores": scores,
            "best_score": scores[0] if scores else None,
            "count": len(scores),
        }

    @staticmethod
    def consensus_score(pose_scores: list[float], method: str = "mean") -> float:
        """
        Combine several scores for one pose into a single value.

        Args:
            pose_scores: Scores for a single pose.
            method: 'mean', 'median' or 'min'. Rosetta energies are
                lower-is-better, so 'min' selects the best decoy.

        Returns:
            Consensus score (0.0 for an empty input).

        Raises:
            FlexPepDockError: If ``method`` is unknown.
        """
        if not pose_scores:
            return 0.0

        if method == "mean":
            return sum(pose_scores) / len(pose_scores)
        if method == "median":
            ordered = sorted(pose_scores)
            mid = len(ordered) // 2
            if len(ordered) % 2 == 0:
                return (ordered[mid - 1] + ordered[mid]) / 2
            return ordered[mid]
        if method == "min":
            return min(pose_scores)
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
    Run the FlexPepDock refinement pipeline.

    Args:
        input_poses: Docked complex PDB files to refine.
        receptor_pdb: Prepared receptor structure.
        peptide_pdb: Prepared peptide structure.
        config: RefinementConfig.
        working_dir: Output directory.
        skip_if_missing: If True, return None when PyRosetta is unavailable
            instead of raising.

    Returns:
        Dict with refinement results, or None when skipped. The result carries
        a ``warnings`` list the caller is expected to surface -- notably when
        fewer decoys were generated than Rosetta recommends.

    Raises:
        FlexPepDockError: If refinement fails, or if PyRosetta is missing and
            ``skip_if_missing`` is False.
    """
    runner = FlexPepDockRunner(receptor_pdb, peptide_pdb, config, working_dir)

    if not runner._check_rosetta_installed():
        if skip_if_missing:
            return None
        runner._require_environment()

    results = runner.run_refinement_pipeline(input_poses)

    warnings = list(runner.warnings)
    if config.decoys_per_pose < RECOMMENDED_DECOYS_PER_POSE:
        warnings.append(
            f"FlexPepDock ran {config.decoys_per_pose} decoy(s) per pose; Rosetta "
            f"recommends at least {RECOMMENDED_DECOYS_PER_POSE} for refinement. "
            "These scores exercise the protocol but are under-sampled for "
            "production conclusions."
        )

    scores = [r["score"] for r in results]
    return {
        "num_poses": len(results),
        "refined_poses": results,
        "working_dir": str(working_dir),
        "best_score": min(scores) if scores else None,
        "decoys_per_pose": config.decoys_per_pose,
        "warnings": warnings,
    }
