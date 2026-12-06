"""
Peptide preparation adapter.

Handles peptide conformer generation or validation from SEQUENCE or PDB source.

SEQUENCE input is built into a real extended-backbone conformer with PyRosetta
(out-of-process, see scripts/build_peptide_from_sequence.py). Without the
Rosetta environment, sequence input fails loudly rather than emitting an
atom-less placeholder.
"""

import subprocess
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
            raise PeptidePreparationError(
                "Biopython not installed. Install with: pip install biopython"
            )

        try:
            parser = PDB.PDBParser(QUIET=True)
            structure = parser.get_structure("peptide", str(self.pdb_path))
            return structure
        except Exception as e:
            raise PeptidePreparationError(f"Failed to parse PDB: {e}")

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
            raise PeptidePreparationError(f"Failed to write peptide PDB: {e}")


BUILD_SCRIPT = "build_peptide_from_sequence.py"

# Building an 8-mer takes a few seconds; the cap is for a hung process.
_BUILD_TIMEOUT_SECONDS = 600


def find_build_script() -> Optional[Path]:
    """Locate the PyRosetta peptide-builder script shipped with this repo."""
    script = Path(__file__).resolve().parents[3] / "scripts" / BUILD_SCRIPT
    return script if script.is_file() else None


def prepare_peptide_from_sequence(
    sequence: str,
    output_path: Path,
    chain_id: str = "B",
) -> None:
    """
    Build a 3D peptide conformer from an amino-acid sequence using PyRosetta.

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
        PeptidePreparationError: If PyRosetta is unavailable, the sequence is
            not buildable, or the result holds no atoms.
    """
    # Imported here to avoid a circular import: the flexpeptide adapter imports
    # from pdb_utils and schema, and this module is imported by the DAG first.
    from peptide_docking.adapters.flexpeptide import find_rosetta_python

    interpreter = find_rosetta_python()
    script = find_build_script()

    if interpreter is None or script is None:
        raise PeptidePreparationError(
            "Cannot build a peptide from sequence: PyRosetta is not available.\n"
            "  Either upload a peptide PDB instead, or install the Rosetta "
            "environment (see ENGINES_SETUP.md).\n"
            f"  Looked for an interpreter via $PYROSETTA_PYTHON and "
            f"{Path(__file__).resolve().parents[3] / '.venv-rosetta' / 'bin' / 'python'}, "
            f"and for the builder at {script or BUILD_SCRIPT}."
        )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    args = [
        str(interpreter),
        str(script),
        "--sequence",
        sequence,
        "--output",
        str(output_path),
        "--chain",
        chain_id,
    ]

    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=_BUILD_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired as exc:
        raise PeptidePreparationError(
            f"Peptide build timed out after {_BUILD_TIMEOUT_SECONDS}s"
        ) from exc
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
        raise PeptidePreparationError(
            f"Peptide builder reported success but wrote no file at {output_path}"
        )

    atom_records = sum(
        1
        for line in output_path.read_text().splitlines()
        if line.startswith(("ATOM", "HETATM"))
    )
    if atom_records == 0:
        raise PeptidePreparationError(
            f"Built peptide {output_path} contains no atoms; the docking engine "
            "cannot use it"
        )


def prepare_peptide(
    source_pdb: Optional[Path],
    sequence: Optional[str],
    output_path: Path,
    validate_chain: Optional[str] = None,
) -> PeptideStructure:
    """
    Prepare peptide structure.

    Args:
        source_pdb: Input PDB file (if source is PDB)
        sequence: Amino acid sequence (if source is SEQUENCE)
        output_path: Normalized output PDB file
        validate_chain: Optional chain ID to validate existence

    Returns:
        PeptideStructure instance

    Raises:
        PeptidePreparationError: If preparation fails
    """
    if source_pdb:
        # Load from PDB
        peptide = PeptideStructure(source_pdb)

        # Validate chain if requested
        if validate_chain and not peptide.has_chain(validate_chain):
            raise PeptidePreparationError(
                f"Chain {validate_chain} not found in peptide. "
                f"Available chains: {list(peptide.chains.keys())}"
            )

        # Write output
        peptide.write(output_path)
        return peptide

    elif sequence:
        # Build a real 3D conformer with PyRosetta, then load it back through
        # the same validation path as an uploaded PDB, so a sequence-derived
        # peptide is held to the same standard.
        chain_id = validate_chain or "B"
        prepare_peptide_from_sequence(sequence, output_path, chain_id=chain_id)

        peptide = PeptideStructure(output_path)
        if not peptide.has_chain(chain_id):
            raise PeptidePreparationError(
                f"Built peptide does not carry the expected chain {chain_id}. "
                f"Available chains: {list(peptide.chains.keys())}"
            )
        return peptide

    else:
        raise PeptidePreparationError("Must provide either source_pdb or sequence")
