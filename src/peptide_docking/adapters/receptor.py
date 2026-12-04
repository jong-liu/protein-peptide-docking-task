"""
Receptor preparation adapter using Biopython and optional PDBFixer.

Provides receptor structure normalization and validation.
"""

from pathlib import Path
from typing import Optional

try:
    from Bio import PDB
    HAS_BIOPYTHON = True
except ImportError:
    HAS_BIOPYTHON = False

try:
    from pdbfixer import PDBFixer
    HAS_PDBFIXER = True
except ImportError:
    HAS_PDBFIXER = False


class ReceptorPreparationError(Exception):
    """Base exception for receptor prep errors."""
    pass


class ReceptorStructure:
    """Wrapper for receptor structure with validation and normalization."""

    def __init__(self, pdb_path: Path):
        """
        Load receptor structure.

        Args:
            pdb_path: Path to PDB file

        Raises:
            ReceptorPreparationError: If file not found or format invalid
        """
        if not pdb_path.exists():
            raise ReceptorPreparationError(f"Receptor PDB not found: {pdb_path}")

        self.pdb_path = pdb_path
        self.structure = self._load_structure()
        self.chains = self._identify_chains()

    def _load_structure(self):
        """Load structure using Biopython."""
        if not HAS_BIOPYTHON:
            raise ReceptorPreparationError(
                "Biopython not installed. Install with: pip install biopython"
            )

        try:
            parser = PDB.PDBParser(QUIET=True)
            structure = parser.get_structure("receptor", str(self.pdb_path))
            return structure
        except Exception as e:
            raise ReceptorPreparationError(f"Failed to parse PDB: {e}")

    def _identify_chains(self) -> dict[str, PDB.Chain.Chain]:
        """Get all chains in structure."""
        chains = {}
        for model in self.structure:
            for chain in model:
                chains[chain.id] = chain
        return chains

    def has_chain(self, chain_id: str) -> bool:
        """Check if chain exists in receptor."""
        return chain_id in self.chains

    def get_chain_length(self, chain_id: str) -> int:
        """Get number of residues in chain."""
        if not self.has_chain(chain_id):
            raise ReceptorPreparationError(f"Chain {chain_id} not found")
        return len(list(self.chains[chain_id]))

    def get_residue_numbers(self, chain_id: str) -> list[int]:
        """Get residue sequence numbers (not sequential)."""
        if not self.has_chain(chain_id):
            raise ReceptorPreparationError(f"Chain {chain_id} not found")

        residues = []
        for residue in self.chains[chain_id]:
            if residue.id[0] == " ":  # Standard residue
                residues.append(residue.id[1])
        return sorted(residues)

    def normalize(self, output_path: Path, use_pdbfixer: bool = True) -> None:
        """
        Normalize receptor structure.

        Args:
            output_path: Path to save normalized PDB
            use_pdbfixer: Use PDBFixer if available (for missing atoms, etc.)

        Raises:
            ReceptorPreparationError: If normalization fails
        """
        if use_pdbfixer and HAS_PDBFIXER:
            self._normalize_with_pdbfixer(output_path)
        else:
            # Fallback: just write as-is
            self._write_structure(output_path)

    def _normalize_with_pdbfixer(self, output_path: Path) -> None:
        """Use PDBFixer for normalization."""
        try:
            fixer = PDBFixer(str(self.pdb_path))
            fixer.findMissingResidues()
            fixer.findNonstandardResidues()
            fixer.replaceNonstandardResidues()
            fixer.removeHeterogens(keepWater=False)
            fixer.addMissingAtoms()
            fixer.addMissingHydrogens(7.0)

            # Write output
            with open(output_path, "w") as f:
                PDB.PDBFile.writeFile(fixer.topology, fixer.positions, f)

        except Exception as e:
            raise ReceptorPreparationError(f"PDBFixer normalization failed: {e}")

    def _write_structure(self, output_path: Path) -> None:
        """Write structure to PDB file (Biopython fallback)."""
        try:
            writer = PDB.PPBuilder()
            # Use structure as-is
            if not HAS_BIOPYTHON:
                raise ReceptorPreparationError("Biopython required for PDB write")

            # Simple copy fallback
            with open(self.pdb_path, "r") as src:
                with open(output_path, "w") as dst:
                    dst.write(src.read())

        except Exception as e:
            raise ReceptorPreparationError(f"Failed to write normalized PDB: {e}")


def prepare_receptor(
    pdb_path: Path,
    output_path: Path,
    validate_chain: Optional[str] = None,
    use_pdbfixer: bool = True,
) -> ReceptorStructure:
    """
    Prepare receptor structure.

    Args:
        pdb_path: Input PDB file
        output_path: Normalized output PDB file
        validate_chain: Optional chain ID to validate existence
        use_pdbfixer: Use PDBFixer for normalization if available

    Returns:
        ReceptorStructure instance

    Raises:
        ReceptorPreparationError: If preparation fails
    """
    receptor = ReceptorStructure(pdb_path)

    # Validate chain if requested
    if validate_chain and not receptor.has_chain(validate_chain):
        raise ReceptorPreparationError(
            f"Chain {validate_chain} not found in receptor. "
            f"Available chains: {list(receptor.chains.keys())}"
        )

    # Normalize
    receptor.normalize(output_path, use_pdbfixer=use_pdbfixer)

    return receptor
