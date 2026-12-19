"""
LightDock docking engine adapter.

Provides subprocess orchestration for LightDock docking runs.

The commands here follow LightDock 0.9.x's actual command-line interface, which
was verified against an installed engine:

    lightdock3_setup.py <receptor.pdb> <ligand.pdb> -s <swarms> -g <glowworms> \
        --seed_points <seed> [-anm -al <lig_modes> -ar <rec_modes> --seed_anm <seed>]
    lightdock3.py setup.json <steps> -c <cores> --seed <seed>
    # then, inside each swarm_N directory:
    lgd_generate_conformations.py ../receptor.pdb ../ligand.pdb gso_<steps>.out <glowworms>
    lgd_cluster_bsas.py gso_<steps>.out
    # then, back at the top level:
    lgd_rank.py <num_swarms> <steps>
    lgd_top.py <receptor.pdb> <ligand.pdb> rank_by_scoring.list <top_n>

Notes that cost real debugging time, kept here so they are not rediscovered:

* There is no ``lightdock`` executable. LightDock ships a set of ``*.py``
  scripts, each with a shebang pointing at its own interpreter.
* ``lgd_generate_conformations.py`` and ``lgd_top.py`` take the *original*
  structure names and prepend ``lightdock_`` themselves, so passing them the
  already-prefixed file fails with "Structure file lightdock_lightdock_... not found".
* The scripts resolve paths relative to the current working directory, so each
  one must run with ``cwd`` set deliberately.
* LightDock 0.9.4 needs Python <= 3.11 (it calls ``ConfigParser.readfp``, which
  Python 3.12 removed) and numpy < 2. Because of that it normally lives in its
  own virtualenv, separate from the one running this package; set
  ``LIGHTDOCK_PATH`` to that environment's ``bin`` directory.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from peptide_docking.pdb_utils import count_atoms, count_ca, normalize_complex, strip_for_dfire
from peptide_docking.schema import DockingConfig


class LightDockError(Exception):
    """Base exception for LightDock errors."""

    pass


# Script names LightDock installs; used for both discovery and invocation.
SETUP_SCRIPT = "lightdock3_setup.py"
RUN_SCRIPT = "lightdock3.py"
CONFORMATIONS_SCRIPT = "lgd_generate_conformations.py"
CLUSTER_SCRIPT = "lgd_cluster_bsas.py"
RANK_SCRIPT = "lgd_rank.py"
TOP_SCRIPT = "lgd_top.py"

# Ranking file produced by lgd_rank.py that orders poses by docking score.
RANKING_FILENAME = "rank_by_scoring.list"

# Chain ids assigned to the two binding partners in a published complex.
# Downstream consumers rely on these: FlexPepDock selects the peptide by chain,
# and RMSD clustering separates peptide atoms from receptor atoms by chain.
RECEPTOR_CHAIN_ID = "A"
PEPTIDE_CHAIN_ID = "B"

# Local names the inputs are copied to inside the working directory. Fixed
# names keep the derived "lightdock_<stem>.pdb" paths predictable for the
# post-processing scripts.
RECEPTOR_LOCAL_NAME = "receptor.pdb"
PEPTIDE_LOCAL_NAME = "peptide.pdb"

# Directory, relative to working_dir, holding the ranked receptor+peptide
# complexes this adapter publishes to the rest of the pipeline.
POSES_DIRNAME = "poses"


def find_lightdock_bin() -> Optional[Path]:
    """Locate the directory holding LightDock's scripts.

    Search order:
      1. ``LIGHTDOCK_PATH`` — either the bin directory or one of the scripts.
      2. ``.venv-engine/bin`` beside the repository root, the convention this
         project uses for the separate Python 3.11 engine environment.
      3. ``PATH``.

    Returns None when LightDock cannot be found.
    """
    env_path = os.environ.get("LIGHTDOCK_PATH")
    if env_path:
        candidate = Path(env_path).expanduser()
        if candidate.is_file():
            candidate = candidate.parent
        if (candidate / SETUP_SCRIPT).is_file():
            return candidate

    # src/peptide_docking/adapters/lightdock.py -> repository root
    repo_root = Path(__file__).resolve().parents[3]
    engine_bin = repo_root / ".venv-engine" / "bin"
    if (engine_bin / SETUP_SCRIPT).is_file():
        return engine_bin

    found = shutil.which(SETUP_SCRIPT)
    if found:
        return Path(found).parent

    return None


def parse_ranking(ranking_file: Path) -> list[dict]:
    """Parse lgd_rank.py's ranking table into ordered records.

    The file is a fixed-width table whose header names the columns; rows are
    already ordered best-first. Only the fields the pipeline consumes are
    extracted, and unparseable rows are skipped rather than aborting the run.
    """
    if not ranking_file.is_file():
        return []

    records: list[dict] = []
    lines = ranking_file.read_text().splitlines()
    if not lines:
        return []

    header = lines[0].split()
    try:
        swarm_i = header.index("Swarm")
        glowworm_i = header.index("Glowworm")
        pdb_i = header.index("PDB")
        score_i = header.index("Scoring")
    except ValueError:
        return []

    # The "Coordinates" column contains spaces inside parentheses, which breaks
    # naive splitting; drop it before splitting on whitespace.
    coord_re = re.compile(r"\([^)]*\)")

    for line in lines[1:]:
        if not line.strip():
            continue
        fields = coord_re.sub("COORDS", line).split()
        if len(fields) != len(header):
            continue
        try:
            records.append(
                {
                    "swarm": int(fields[swarm_i]),
                    "glowworm": int(fields[glowworm_i]),
                    "pdb": fields[pdb_i],
                    "score": float(fields[score_i]),
                }
            )
        except (ValueError, IndexError):
            continue

    return records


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
        self.receptor_pdb = Path(receptor_pdb)
        self.peptide_pdb = Path(peptide_pdb)
        self.config = config
        self.working_dir = Path(working_dir)

        # Validate inputs
        if not self.receptor_pdb.exists():
            raise LightDockError(f"Receptor PDB not found: {receptor_pdb}")
        if not self.peptide_pdb.exists():
            raise LightDockError(f"Peptide PDB not found: {peptide_pdb}")
        if config.swarms < 1 or config.glowworms < 1 or config.steps < 1:
            raise LightDockError("Docking parameters must be positive integers")

        # Ensure working directory exists
        self.working_dir.mkdir(parents=True, exist_ok=True)

        self._bin: Optional[Path] = None

        # Populated by setup(): which atoms had to be removed from each input
        # for the DFIRE scoring function to accept it.
        self.stripped_atoms: dict = {}

    # ── Engine discovery ──────────────────────────────────────────────

    @property
    def bin_dir(self) -> Path:
        """Directory holding LightDock's scripts; raises if unavailable."""
        if self._bin is None:
            found = find_lightdock_bin()
            if found is None:
                raise LightDockError(
                    "LightDock not installed or not found. Install it into a "
                    "Python <=3.11 environment and point LIGHTDOCK_PATH at that "
                    "environment's bin directory."
                )
            self._bin = found
        return self._bin

    def _check_lightdock_installed(self) -> bool:
        """Check if LightDock is installed and accessible."""
        return find_lightdock_bin() is not None

    def _exec(
        self,
        script: str,
        args: list[str],
        cwd: Path,
        timeout: int,
        what: str,
    ) -> subprocess.CompletedProcess:
        """Run one LightDock script, raising LightDockError on any failure."""
        cmd = [str(self.bin_dir / script), *args]
        try:
            result = subprocess.run(
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise LightDockError(f"LightDock {what} timed out after {timeout}s") from None
        except FileNotFoundError:
            raise LightDockError(f"LightDock script not found: {cmd[0]}. Check LIGHTDOCK_PATH.") from None

        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise LightDockError(f"LightDock {what} failed: {detail[-2000:]}")

        return result

    # ── Pipeline phases ───────────────────────────────────────────────

    @property
    def _local_receptor(self) -> Path:
        return self.working_dir / RECEPTOR_LOCAL_NAME

    @property
    def _local_peptide(self) -> Path:
        return self.working_dir / PEPTIDE_LOCAL_NAME

    @staticmethod
    def _clamp_anm_modes(pdb: Path, requested: int) -> int:
        """
        Clamp an ANM mode request to the number the structure can actually yield.

        LightDock builds its ANM from CA atoms (one node per residue) and, for a
        connected set of ``N`` nodes, ProDy returns ``3N - 6`` non-trivial modes
        (verified: 6 CA -> 12). Asking for more than exist crashes LightDock
        before it can pad -- it multiplies a ``(…, requested)`` array by a
        ``(calculated,)`` one -- so the request must never exceed ``3N - 6``.
        This matters for the peptide (few residues) and for an unusually small
        uploaded receptor; a real receptor's ceiling is far above the default.
        """
        n_residues = count_ca(pdb)
        available = max(1, 3 * n_residues - 6)
        return max(1, min(requested, available))

    def _anm_ligand_modes(self) -> int:
        """ANM modes for the peptide, clamped. Reads the stripped working copy
        when present (exactly the residues LightDock sees), else the input."""
        source = self._local_peptide if self._local_peptide.is_file() else self.peptide_pdb
        return self._clamp_anm_modes(source, self.config.anm_lig)

    def _anm_receptor_modes(self) -> int:
        """ANM modes for the receptor, clamped. A real receptor is large enough
        that this returns the configured value unchanged; the clamp only bites
        for an unusually small structure."""
        source = self._local_receptor if self._local_receptor.is_file() else self.receptor_pdb
        return self._clamp_anm_modes(source, self.config.anm_rec)

    def _build_setup_args(self, restraints_file: Optional[Path]) -> list[str]:
        """
        Assemble the ``lightdock3_setup.py`` argument list.

        Pure (no side effects beyond reading the restraints/peptide files) so it
        can be asserted on directly in tests, where running the real engine is
        neither possible nor desirable.
        """
        args = [
            RECEPTOR_LOCAL_NAME,
            PEPTIDE_LOCAL_NAME,
            "-s",
            str(self.config.swarms),
            "-g",
            str(self.config.glowworms),
            # Fix the stochastic starting-point placement so a given input maps
            # to a deterministic set of swarms (the project's "deterministic
            # Top 9" contract).
            "--seed_points",
            str(self.config.seed),
        ]

        # Backbone flexibility. Without this the peptide docks as a rigid body,
        # which cannot reach a bound backbone that differs from the free-state
        # starting conformer -- the core reason a dedicated peptide protocol
        # exists. anm_lig is clamped to the modes a short peptide can support.
        if self.config.use_anm:
            args += [
                "-anm",
                "-al",
                str(self._anm_ligand_modes()),
                "-ar",
                str(self._anm_receptor_modes()),
                "--seed_anm",
                str(self.config.seed),
            ]

        if restraints_file is not None:
            restraints_file = Path(restraints_file)
            if not restraints_file.is_file():
                raise LightDockError(f"Restraints file not found: {restraints_file}")
            args += ["-r", str(restraints_file.resolve())]

            # With restraints, LightDock ignores -s and instead keeps up to
            # swarms_per_restraint swarms around each restrained residue
            # (default 20). Left alone, a 2-swarm request became 60 swarms — a
            # 30x compute blow-up. Scale -spr so the total tracks the configured
            # budget instead.
            num_restraints = sum(
                1 for line in restraints_file.read_text().splitlines() if line.strip().startswith(("R ", "L "))
            )
            if num_restraints:
                # Floor of 2: with one swarm per restraint the surface-point
                # convex hull can be left with 3 points, and Qhull needs 4
                # ("not enough points(3) to construct initial simplex"). The
                # resulting total can still exceed config.swarms when there are
                # few restrained residues; analyze() reports the count that was
                # actually run as "num_swarms".
                per_restraint = max(2, -(-self.config.swarms // num_restraints))  # ceil division
                args += ["-spr", str(per_restraint)]

        return args

    def setup(self, restraints_file: Optional[Path] = None) -> None:
        """
        Set up the LightDock simulation.

        Runs ``lightdock3_setup.py``, creating setup.json, the processed
        ``lightdock_*.pdb`` structures and one ``swarm_N`` directory per swarm.

        Args:
            restraints_file: Optional LightDock restraints file (binding site)

        Raises:
            LightDockError: If setup fails
        """
        # Copy inputs in under fixed names: the scripts derive their own
        # "lightdock_<stem>.pdb" names from these and resolve them relatively.
        #
        # Hydrogens are stripped on the way in. LightDock's default DFIRE
        # scoring function refuses any structure containing them
        # ("DFIRE only supports standard aminoacids without hydrogens"), which
        # rules out most real inputs -- MD snapshots, NMR models, and anything
        # Rosetta builds. LightDock's own --noh flag is not sufficient: it
        # misses numeric-prefixed names such as "1H"/"2H" on N-terminal amines,
        # so the run still aborts. The prepared artifacts keep their hydrogens;
        # only this working copy is stripped.
        receptor_strip = strip_for_dfire(self.receptor_pdb, self._local_receptor)
        peptide_strip = strip_for_dfire(self.peptide_pdb, self._local_peptide)
        self.stripped_atoms = {
            "receptor": receptor_strip,
            "peptide": peptide_strip,
        }

        # Built after stripping so _anm_ligand_modes() counts the residues
        # LightDock will actually see.
        args = self._build_setup_args(restraints_file)

        self._exec(SETUP_SCRIPT, args, self.working_dir, timeout=600, what="setup")

        if not (self.working_dir / "setup.json").is_file():
            raise LightDockError("LightDock setup produced no setup.json")

    def run(self) -> None:
        """
        Run the LightDock docking simulation.

        Runs ``lightdock3.py``, producing ``swarm_N/gso_<steps>.out``.

        Raises:
            LightDockError: If the run fails
        """
        setup_file = self.working_dir / "setup.json"
        if not setup_file.exists():
            raise LightDockError("LightDock setup.json not found. Run setup() first.")

        self._exec(
            RUN_SCRIPT,
            [
                "setup.json",
                str(self.config.steps),
                "-c",
                str(self.config.max_workers),
                # Fix the GSO seed too, so the glowworm search is reproducible on
                # top of the deterministic starting points from setup().
                "--seed",
                str(self.config.seed),
            ],
            self.working_dir,
            timeout=7200,  # 2 hours
            what="run",
        )

    def _swarm_dirs(self) -> list[Path]:
        """Swarm directories, ordered by swarm index."""
        dirs = [d for d in self.working_dir.glob("swarm_*") if d.is_dir() and d.name.split("_")[-1].isdigit()]
        return sorted(dirs, key=lambda d: int(d.name.split("_")[-1]))

    def analyze(self, top_n: int = 10) -> dict:
        """
        Turn the simulation output into ranked receptor+peptide complexes.

        Generates per-swarm conformations, clusters them, ranks all swarms by
        docking score, then materialises the best ``top_n`` complexes as
        ``poses/pose_001.pdb`` ... inside the working directory.

        Args:
            top_n: Number of ranked complexes to generate

        Returns:
            Dictionary with pose files, scores and the ranking file path

        Raises:
            LightDockError: If analysis fails
        """
        swarm_dirs = self._swarm_dirs()
        if not swarm_dirs:
            raise LightDockError("No LightDock swarm directories found")

        gso_name = f"gso_{self.config.steps}.out"

        for swarm_dir in swarm_dirs:
            gso_file = swarm_dir / gso_name
            if not gso_file.is_file():
                raise LightDockError(f"LightDock output {gso_name} missing in {swarm_dir.name}")

            # Paths are relative to the swarm directory, and the originals (not
            # the lightdock_-prefixed copies) must be named here.
            self._exec(
                CONFORMATIONS_SCRIPT,
                [
                    f"../{RECEPTOR_LOCAL_NAME}",
                    f"../{PEPTIDE_LOCAL_NAME}",
                    gso_name,
                    str(self.config.glowworms),
                ],
                swarm_dir,
                timeout=1800,
                what=f"conformation generation ({swarm_dir.name})",
            )
            self._exec(
                CLUSTER_SCRIPT,
                [gso_name],
                swarm_dir,
                timeout=1800,
                what=f"clustering ({swarm_dir.name})",
            )

        self._exec(
            RANK_SCRIPT,
            [str(len(swarm_dirs)), str(self.config.steps)],
            self.working_dir,
            timeout=1800,
            what="ranking",
        )

        ranking_file = self.working_dir / RANKING_FILENAME
        ranking = parse_ranking(ranking_file)
        if not ranking:
            raise LightDockError(f"LightDock ranking produced no usable poses ({RANKING_FILENAME})")

        requested = max(1, min(top_n, len(ranking)))
        self._exec(
            TOP_SCRIPT,
            [
                RECEPTOR_LOCAL_NAME,
                PEPTIDE_LOCAL_NAME,
                RANKING_FILENAME,
                str(requested),
            ],
            self.working_dir,
            timeout=1800,
            what="top-pose generation",
        )

        # lgd_top.py writes top_1.pdb ... top_N.pdb; republish them under
        # stable zero-padded names so downstream globbing sorts correctly and
        # cannot confuse them with the processed input structures.
        poses_dir = self.working_dir / POSES_DIRNAME
        poses_dir.mkdir(parents=True, exist_ok=True)

        # lgd_top.py concatenates the receptor and the docked peptide verbatim,
        # so both keep chain "A" and both restart their atom serials. Normalise
        # each complex into receptor=chain A / peptide=chain B with continuous
        # serials and TER records: FlexPepDock picks its binding partners by
        # chain, and RMSD clustering needs to know which atoms are the peptide.
        # The atom counts come from the processed inputs, so the split is exact
        # rather than inferred.
        receptor_atoms = count_atoms(self.working_dir / f"lightdock_{RECEPTOR_LOCAL_NAME}")

        pose_files: list[str] = []
        scores: list[float] = []
        for rank in range(1, requested + 1):
            produced = self.working_dir / f"top_{rank}.pdb"
            if not produced.is_file():
                break
            target = poses_dir / f"pose_{rank:03d}.pdb"
            shutil.move(str(produced), str(target))
            normalize_complex(
                target,
                target,
                receptor_atom_count=receptor_atoms,
                receptor_chain=RECEPTOR_CHAIN_ID,
                peptide_chain=PEPTIDE_CHAIN_ID,
            )
            pose_files.append(str(target))
            scores.append(ranking[rank - 1]["score"])

        if not pose_files:
            raise LightDockError("LightDock generated no top complexes")

        # Record the ranking alongside the poses so later stages and the report
        # can attribute scores without re-parsing LightDock's table.
        (poses_dir / "ranking.json").write_text(
            json.dumps(
                [{"pose": Path(p).name, "score": s, **r} for p, s, r in zip(pose_files, scores, ranking, strict=False)],
                indent=2,
            )
        )

        return {
            "num_poses": len(pose_files),
            "pose_files": pose_files,
            "scores": scores,
            "ranking_file": str(ranking_file),
            "num_swarms": len(swarm_dirs),
        }

    def run_full_pipeline(
        self,
        top_n: int = 10,
        restraints_file: Optional[Path] = None,
    ) -> dict:
        """
        Run the complete LightDock pipeline: setup → run → analyze.

        Returns:
            Dictionary with results (pose files, scores, counts)

        Raises:
            LightDockError: If any step fails
        """
        self.setup(restraints_file=restraints_file)
        self.run()
        return self.analyze(top_n=top_n)


def run_lightdock_docking(
    receptor_pdb: Path,
    peptide_pdb: Path,
    config: DockingConfig,
    working_dir: Path,
    skip_if_missing: bool = True,
    top_n: int = 10,
    restraints_file: Optional[Path] = None,
) -> Optional[dict]:
    """
    Run LightDock docking.

    Args:
        receptor_pdb: Prepared receptor PDB
        peptide_pdb: Prepared peptide PDB
        config: DockingConfig with swarms, glowworms, steps
        working_dir: Output directory
        skip_if_missing: If True, return None if LightDock not installed instead of raising
        top_n: Number of ranked complexes to generate
        restraints_file: Optional LightDock restraints file (binding site)

    Returns:
        Dictionary with pose files and results, or None if skipped

    Raises:
        LightDockError: If docking fails (unless skip_if_missing=True)
    """
    runner = LightDockRunner(receptor_pdb, peptide_pdb, config, working_dir)

    if skip_if_missing and not runner._check_lightdock_installed():
        return None

    return runner.run_full_pipeline(top_n=top_n, restraints_file=restraints_file)
