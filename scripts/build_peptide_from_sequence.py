#!/usr/bin/env python
"""
PyRosetta driver that builds a 3D peptide conformer from an amino-acid sequence.

Executed as a subprocess by ``peptide_docking.adapters.peptide`` using the
PyRosetta environment's interpreter (see ``ENGINES_SETUP.md``), for the same
reasons as ``flexpepdock_refine.py``: PyRosetta needs ``numpy>=2`` while the
LightDock environment is pinned to ``numpy<2``, and ``pyrosetta.init()`` sets
one-shot global process state.

What it produces
----------------
An **extended** backbone conformer (phi/psi/omega set to -135/135/180), which
is the conventional starting point for peptide docking: it makes no claim about
the bound conformation and lets the docking and refinement stages do the
sampling. This is structure *generation* from sequence, not complex prediction
-- the receptor and the binding mode still come entirely from LightDock and
FlexPepDock.

Replaces a previous stub that wrote a PDB containing only HEADER/REMARK/END
records -- a file with zero atoms, which the docking engine could not use and
which raised no error.
"""

import argparse
import json
import sys
from pathlib import Path

# The 20 standard amino acids in one-letter code. Anything else (including the
# ambiguity codes B/J/O/U/X/Z) has no single residue type to build.
STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")

# Extended-chain backbone torsions, in degrees.
EXTENDED_PHI = -135.0
EXTENDED_PSI = 135.0
EXTENDED_OMEGA = 180.0

MAX_PEPTIDE_LENGTH = 100


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence", required=True, help="One-letter amino-acid sequence")
    parser.add_argument("--output", required=True, help="Output PDB path")
    parser.add_argument("--chain", default="B", help="Chain id for the output")
    parser.add_argument(
        "--json-out", help="Optional path to write a JSON summary of the build"
    )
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

    import pyrosetta  # noqa: E402 -- deferred until after argument validation

    pyrosetta.init("-mute all", silent=True)

    pose = pyrosetta.pose_from_sequence(sequence, "fa_standard")

    # pose_from_sequence yields an unspecified backbone; set an explicit
    # extended conformation so the starting structure is reproducible.
    for residue in range(1, pose.total_residue() + 1):
        pose.set_phi(residue, EXTENDED_PHI)
        pose.set_psi(residue, EXTENDED_PSI)
        pose.set_omega(residue, EXTENDED_OMEGA)

    # pose_from_sequence leaves no PDB chain information, which would make the
    # output chain blank. Downstream stages select the peptide by chain id.
    info = pyrosetta.rosetta.core.pose.PDBInfo(pose)
    for residue in range(1, pose.total_residue() + 1):
        info.chain(residue, args.chain)
        info.number(residue, residue)
    pose.pdb_info(info)

    pose.dump_pdb(str(output))

    atom_records = sum(
        1
        for line in output.read_text().splitlines()
        if line.startswith(("ATOM", "HETATM"))
    )
    if atom_records == 0:
        raise SystemExit(
            f"FATAL: built peptide {output} contains no atoms; refusing to "
            "report success"
        )

    summary = {
        "sequence": sequence,
        "num_residues": pose.total_residue(),
        "atom_records": atom_records,
        "chain": args.chain,
        "output": str(output),
        "conformation": "extended",
    }
    if args.json_out:
        json_out = Path(args.json_out)
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
