"""
Peptide preparation adapter.

Handles peptide conformer generation or validation from SEQUENCE or PDB source.

SEQUENCE input is built into a real extended-backbone conformer with
PeptideBuilder (out-of-process, see scripts/build_peptide_from_sequence.py).
Without PeptideBuilder/Biopython, sequence input fails loudly rather than
emitting an atom-less placeholder.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

try:
    from Bio import PDB

    HAS_BIOPYTHON = True
except ImportError:
    HAS_BIOPYTHON = False


class PeptidePreparationError(Exception):
    """Base exception for peptide prep errors."""

    pass


class PeptideStructure:
    """Wrapper for peptide structure with validation."""

    def __init__(self, pdb_path: Path):
        """
        Load peptide structure from PDB.

        Args:
            pdb_path: Path to PDB file

        Raises:
            PeptidePreparationError: If file not found or invalid
        """
        if not pdb_path.exists():
            raise PeptidePreparationError(f"Peptide PDB not found: {pdb_path}")

        self.pdb_path = pdb_path
        self.structure = self._load_structure()
        self.chains = self._identify_chains()

    def _load_structure(self):
        """Load structure using Biopython."""
        if not HAS_BIOPYTHON:
            raise PeptidePreparationError("Biopython not installed. Install with: pip install biopython")

        try:
            parser = PDB.PDBParser(QUIET=True)
            structure = parser.get_structure("peptide", str(self.pdb_path))
            return structure
        except Exception as e:
            raise PeptidePreparationError(f"Failed to parse PDB: {e}") from e

    def _identify_chains(self) -> dict[str, PDB.Chain.Chain]:
        """Get all chains in structure."""
        chains = {}
        for model in self.structure:
            for chain in model:
                chains[chain.id] = chain
        return chains

    def has_chain(self, chain_id: str) -> bool:
        """Check if chain exists in peptide."""
        return chain_id in self.chains

    def get_chain_length(self, chain_id: str) -> int:
        """Get number of residues in peptide chain."""
        if not self.has_chain(chain_id):
            raise PeptidePreparationError(f"Chain {chain_id} not found")
        return len(list(self.chains[chain_id]))

    def write(self, output_path: Path) -> None:
        """Write peptide structure to PDB file."""
        try:
            if not HAS_BIOPYTHON:
                raise PeptidePreparationError("Biopython required for PDB write")

            # Simple copy fallback
            with open(self.pdb_path, "r") as src:
                with open(output_path, "w") as dst:
                    dst.write(src.read())

        except Exception as e:
            raise PeptidePreparationError(f"Failed to write peptide PDB: {e}") from e


BUILD_SCRIPT = "build_peptide_from_sequence.py"
FOLD_SCRIPT = "fold_peptide_esmfold.py"

# Building an 8-mer takes a few seconds; the cap is for a hung process.
_BUILD_TIMEOUT_SECONDS = 600
# ESMFold loads a ~2.8 GB model and runs GPU inference; the first call may also
# download the weights. Give it a generous cap for a hung process.
_FOLD_TIMEOUT_SECONDS = 1800

_REPO_ROOT = Path(__file__).resolve().parents[3]


def find_build_script() -> Optional[Path]:
    """Locate the PeptideBuilder peptide-builder script shipped with this repo."""
    script = _REPO_ROOT / "scripts" / BUILD_SCRIPT
    return script if script.is_file() else None


def find_fold_script() -> Optional[Path]:
    """Locate the ESMFold peptide-folding script shipped with this repo."""
    script = _REPO_ROOT / "scripts" / FOLD_SCRIPT
    return script if script.is_file() else None


def find_fold_python() -> Optional[Path]:
    """Locate the Python interpreter of the dedicated ESMFold venv (.venv-fold).

    ESMFold needs torch + transformers, which conflict with the pipeline's own
    environment, so it runs out-of-process in its own venv, mirroring how the
    LightDock and FlexPepDock engines are isolated.
    """
    python = _REPO_ROOT / ".venv-fold" / "bin" / "python"
    return python if python.is_file() else None


def prepare_peptide_from_sequence_esmfold(
    sequence: str,
    output_path: Path,
    chain_id: str = "B",
    json_out: Optional[Path] = None,
) -> None:
    """Predict a 3D peptide conformer from a sequence with local ESMFold.

    Runs ``scripts/fold_peptide_esmfold.py`` inside ``.venv-fold``. Produces a
    folded starting conformation (chain ``chain_id``) rather than the extended
    backbone the PeptideBuilder path emits. Runs entirely on the host; no
    sequence leaves the machine.

    Raises:
        PeptidePreparationError: If the ESMFold venv/script is missing, the fold
            fails, or the result holds no atoms.
    """
    script = find_fold_script()
    if script is None:
        raise PeptidePreparationError(
            f"Cannot fold a peptide: the ESMFold driver was not found at {_REPO_ROOT / 'scripts' / FOLD_SCRIPT}."
        )

    fold_python = find_fold_python()
    if fold_python is None:
        raise PeptidePreparationError(
            "Cannot fold a peptide: the ESMFold environment (.venv-fold) was not "
            "found. Create it with torch + transformers, or choose the extended "
            "builder instead."
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    args = [
        str(fold_python),
        str(script),
        "--sequence",
        sequence,
        "--output",
        str(output_path),
        "--chain",
        chain_id,
    ]
    if json_out is not None:
        args.extend(["--json-out", str(json_out)])

    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=_FOLD_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise PeptidePreparationError(f"ESMFold timed out after {_FOLD_TIMEOUT_SECONDS}s") from exc
    except OSError as exc:
        raise PeptidePreparationError(f"Could not run the ESMFold driver: {exc}") from exc

    if result.returncode != 0:
        combined = f"{result.stdout}\n{result.stderr}"
        fatal = [line for line in combined.splitlines() if line.startswith("FATAL:")]
        detail = fatal[0][len("FATAL:") :].strip() if fatal else combined.strip()[-500:]
        raise PeptidePreparationError(f"ESMFold failed: {detail}")

    if not output_path.is_file():
        raise PeptidePreparationError(f"ESMFold reported success but wrote no file at {output_path}")

    atom_records = sum(1 for line in output_path.read_text().splitlines() if line.startswith(("ATOM", "HETATM")))
    if atom_records == 0:
        raise PeptidePreparationError(
            f"ESMFold peptide {output_path} contains no atoms; the docking engine cannot use it"
        )


def prepare_peptide_from_sequence(
    sequence: str,
    output_path: Path,
    chain_id: str = "B",
    json_out: Optional[Path] = None,
) -> None:
    """
    Build a 3D peptide conformer from an amino-acid sequence using PeptideBuilder.

    Produces an extended-backbone conformer, the conventional starting point
    for peptide docking: it asserts nothing about the bound conformation and
    leaves the sampling to LightDock and FlexPepDock.

    This previously wrote a PDB containing only HEADER/REMARK/END -- a file
    with zero atoms that the docking engine could not use, and which reported
    success. Any failure now raises instead.

    Args:
        sequence: Amino acid sequence (single letter code)
        output_path: Output PDB file
        chain_id: Chain identifier for output

    Raises:
        PeptidePreparationError: If PeptideBuilder is unavailable, the sequence is
            not buildable, or the result holds no atoms.
    """
    script = find_build_script()

    if script is None:
        raise PeptidePreparationError(
            "Cannot build a peptide from sequence: the PeptideBuilder driver "
            f"was not found at {script or BUILD_SCRIPT}. Upload a peptide PDB "
            "instead."
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable,
        str(script),
        "--sequence",
        sequence,
        "--output",
        str(output_path),
        "--chain",
        chain_id,
    ]
    if json_out is not None:
        args.extend(["--json-out", str(json_out)])

    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=_BUILD_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise PeptidePreparationError(f"Peptide build timed out after {_BUILD_TIMEOUT_SECONDS}s") from exc
    except OSError as exc:
        raise PeptidePreparationError(f"Could not run the peptide builder: {exc}") from exc

    if result.returncode != 0:
        # The driver reports user-facing problems as "FATAL: ..." lines; surface
        # those verbatim rather than a generic exit-code message.
        combined = f"{result.stdout}\n{result.stderr}"
        fatal = [line for line in combined.splitlines() if line.startswith("FATAL:")]
        detail = fatal[0][len("FATAL:") :].strip() if fatal else combined.strip()[-500:]
        raise PeptidePreparationError(f"Peptide build failed: {detail}")

    if not output_path.is_file():
        raise PeptidePreparationError(f"Peptide builder reported success but wrote no file at {output_path}")

    atom_records = sum(1 for line in output_path.read_text().splitlines() if line.startswith(("ATOM", "HETATM")))
    if atom_records == 0:
        raise PeptidePreparationError(
            f"Built peptide {output_path} contains no atoms; the docking engine " "cannot use it"
        )


# A peptide coordinate record carries its chain ID in column 22 (index 21).
_COORD_PREFIXES = ("ATOM", "HETATM")
_PEP_CHAIN_COL = 21


def _filter_single_chain(src: Path, dst: Path, chain_id: str) -> None:
    """Write only ``chain_id``'s coordinate records from ``src`` to ``dst``.

    An uploaded peptide may be multi-chain or extracted from a complex; reducing
    it to the one chosen chain keeps LightDock from docking extra chains as the
    ligand.
    """
    kept = []
    for line in src.read_text().splitlines():
        if line.startswith(_COORD_PREFIXES):
            if len(line) > _PEP_CHAIN_COL and line[_PEP_CHAIN_COL] == chain_id:
                kept.append(line)
        elif line.startswith(("MODEL", "ENDMDL")):
            continue
    if not any(line.startswith(_COORD_PREFIXES) for line in kept):
        raise PeptidePreparationError(f"No atoms found for peptide chain {chain_id}")
    dst.write_text("\n".join(kept) + "\nEND\n")


def _relabel_chain(path: Path, chain_id: str) -> None:
    """Rewrite the chain-ID column of every coordinate record in ``path``."""
    out = []
    for line in path.read_text().splitlines():
        if line.startswith(_COORD_PREFIXES) and len(line) > _PEP_CHAIN_COL:
            line = line[:_PEP_CHAIN_COL] + chain_id + line[_PEP_CHAIN_COL + 1 :]
        out.append(line)
    path.write_text("\n".join(out) + "\n")


def _build_sequence_structure(
    sequence: str,
    output_path: Path,
    chain_id: str,
    json_out: Path,
    structure_method: str,
) -> None:
    """Model a sequence-derived peptide structure by the chosen method.

    - ``extended``: PeptideBuilder extended backbone only.
    - ``esmfold``: ESMFold only (raises if unavailable).
    - ``auto`` (default): ESMFold, falling back to the extended builder if
      ESMFold is unavailable or fails, recording the fallback in the metadata.
    """
    if structure_method == "extended":
        prepare_peptide_from_sequence(sequence, output_path, chain_id=chain_id, json_out=json_out)
        return

    if structure_method == "esmfold":
        prepare_peptide_from_sequence_esmfold(sequence, output_path, chain_id=chain_id, json_out=json_out)
        return

    # auto: prefer ESMFold, fall back to the extended builder.
    try:
        prepare_peptide_from_sequence_esmfold(sequence, output_path, chain_id=chain_id, json_out=json_out)
        return
    except PeptidePreparationError as esmfold_exc:
        prepare_peptide_from_sequence(sequence, output_path, chain_id=chain_id, json_out=json_out)
        _annotate_fallback(json_out, reason=str(esmfold_exc))


def _annotate_fallback(json_out: Path, reason: str) -> None:
    """Record, in the build metadata, that ESMFold was tried and fell back."""
    try:
        if json_out.is_file():
            data = json.loads(json_out.read_text())
            data["fallback_from"] = "esmfold"
            data["fallback_reason"] = reason[:500]
            json_out.write_text(json.dumps(data, indent=2))
    except (OSError, ValueError):
        # Metadata is best-effort; a bad annotation must not fail the build.
        pass


def prepare_peptide(
    source_pdb: Optional[Path],
    sequence: Optional[str],
    output_path: Path,
    conformer_count: int = 1,
    validate_chain: Optional[str] = None,
    extract_chain: Optional[str] = None,
    relabel_chain: Optional[str] = None,
    structure_method: str = "auto",
) -> PeptideStructure:
    """
    Prepare peptide structure.

    Args:
        source_pdb: Input PDB file (if source is PDB)
        sequence: Amino acid sequence (if source is SEQUENCE)
        output_path: Normalized output PDB file
        conformer_count: Number of sequence-derived conformers (currently exactly 1)
        validate_chain: Optional chain ID to validate existence (after relabel)
        extract_chain: If set, isolate only this chain of an uploaded PDB before
            writing, so a multi-chain upload is reduced to the peptide alone.
        relabel_chain: If set, rewrite the extracted peptide's chain ID to this,
            so an uploaded peptide becomes the canonical chain B the rest of the
            pipeline keys off (lightdock/clustering/normalize all assume B).
        structure_method: For sequence input, how to model the structure:
            "auto" (ESMFold, fall back to extended builder), "esmfold"
            (ESMFold only), or "extended" (PeptideBuilder only). Ignored for PDB.

    Returns:
        PeptideStructure instance

    Raises:
        PeptidePreparationError: If preparation fails
    """
    if source_pdb:
        if not source_pdb.exists():
            raise PeptidePreparationError(f"Peptide PDB not found: {source_pdb}")

        # Isolate the chosen chain and/or relabel it before loading, mirroring how
        # the receptor is reduced to a single chain relabeled "A".
        if extract_chain or relabel_chain:
            _filter_single_chain(source_pdb, output_path, extract_chain or (relabel_chain or validate_chain))
            if relabel_chain:
                _relabel_chain(output_path, relabel_chain)
            peptide = PeptideStructure(output_path)
            if validate_chain and not peptide.has_chain(validate_chain):
                raise PeptidePreparationError(
                    f"Chain {validate_chain} not present after preparation. "
                    f"Available chains: {list(peptide.chains.keys())}"
                )
            return peptide

        # No chain surgery requested: validate and copy through as-is.
        peptide = PeptideStructure(source_pdb)
        if validate_chain and not peptide.has_chain(validate_chain):
            raise PeptidePreparationError(
                f"Chain {validate_chain} not found in peptide. " f"Available chains: {list(peptide.chains.keys())}"
            )
        peptide.write(output_path)
        return peptide

    elif sequence:
        # Build a real 3D conformer with PeptideBuilder, then load it back through
        # the same validation path as an uploaded PDB, so a sequence-derived
        # peptide is held to the same standard.
        if conformer_count != 1:
            raise PeptidePreparationError(
                "Sequence-derived peptide generation currently supports exactly " "one extended conformer"
            )
        chain_id = validate_chain or "B"
        json_out = output_path.with_suffix(".json")
        _build_sequence_structure(
            sequence=sequence,
            output_path=output_path,
            chain_id=chain_id,
            json_out=json_out,
            structure_method=(structure_method or "auto").lower(),
        )

        peptide = PeptideStructure(output_path)
        if not peptide.has_chain(chain_id):
            raise PeptidePreparationError(
                f"Built peptide does not carry the expected chain {chain_id}. "
                f"Available chains: {list(peptide.chains.keys())}"
            )
        return peptide

    else:
        raise PeptidePreparationError("Must provide either source_pdb or sequence")
