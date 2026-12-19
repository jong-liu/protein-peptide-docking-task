#!/usr/bin/env python
"""Build a 3D extended peptide conformer from an amino-acid sequence."""

import argparse
import json
import sys
from pathlib import Path

# The 20 standard amino acids in one-letter code. Anything else (including the
# ambiguity codes B/J/O/U/X/Z) has no single residue type to build.
STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")

MAX_PEPTIDE_LENGTH = 100


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence", required=True, help="One-letter amino-acid sequence")
    parser.add_argument("--output", required=True, help="Output PDB path")
    parser.add_argument("--chain", default="B", help="Chain id for the output")
    parser.add_argument("--json-out", help="Optional path to write a JSON summary of the build")
    return parser


def validate_sequence(raw: str) -> str:
    """
    Normalise and check a peptide sequence.

    Raises:
        SystemExit: With a message naming the offending characters, so the
            caller can surface it to the end user.
    """
    sequence = "".join(raw.split()).upper()
    if not sequence:
        raise SystemExit("FATAL: peptide sequence is empty")
    if len(sequence) > MAX_PEPTIDE_LENGTH:
        raise SystemExit(
            f"FATAL: peptide sequence is {len(sequence)} residues; the limit is "
            f"{MAX_PEPTIDE_LENGTH}. Longer chains are not peptides and should be "
            "supplied as a PDB structure."
        )
    invalid = sorted(set(sequence) - STANDARD_AA)
    if invalid:
        raise SystemExit(
            f"FATAL: sequence contains non-standard residue code(s): {''.join(invalid)}. "
            "Only the 20 standard amino acids (ACDEFGHIKLMNPQRSTVWY) can be built."
        )
    return sequence


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    sequence = validate_sequence(args.sequence)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        import PeptideBuilder
        from Bio.PDB import PDBIO
    except ImportError as exc:
        raise SystemExit(
            "FATAL: PeptideBuilder/Biopython is not available. " "Install with: uv pip install -e ."
        ) from exc

    structure = PeptideBuilder.make_extended_structure(sequence)

    # PeptideBuilder's add_terminal_OXT() looks up the final residue through
    # chain "A" internally, so add it before normalizing the pipeline chain to B.
    PeptideBuilder.add_terminal_OXT(structure)

    for model in structure:
        model.id = 0
        if len(model) == 0:
            raise SystemExit("FATAL: PeptideBuilder created an empty model")
        for chain in model:
            chain.id = args.chain
        for residue_number, residue in enumerate(model.get_residues(), 1):
            residue.id = (" ", residue_number, " ")

    pdb_io = PDBIO()
    pdb_io.set_structure(structure)
    pdb_io.save(str(output))

    atom_records = sum(1 for line in output.read_text().splitlines() if line.startswith(("ATOM", "HETATM")))
    if atom_records == 0:
        raise SystemExit(f"FATAL: built peptide {output} contains no atoms; refusing to " "report success")

    summary = {
        "sequence": sequence,
        "num_residues": len(sequence),
        "atom_records": atom_records,
        "chain": args.chain,
        "output": str(output),
        "conformation": "extended",
        "builder": "PeptideBuilder",
        "builder_version": getattr(__import__("PeptideBuilder"), "__version__", "1.1.0"),
    }
    if args.json_out:
        json_out = Path(args.json_out)
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
