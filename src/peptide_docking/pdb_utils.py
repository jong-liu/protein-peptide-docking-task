"""
PDB record helpers shared by the engine adapters.

The main entry point is :func:`normalize_complex`, which turns the
receptor+peptide complexes produced by LightDock's ``lgd_top.py`` into
standards-conforming PDB files.

Why this is needed
------------------
``lgd_top.py`` emits a complex by concatenating the receptor and the docked
peptide verbatim. Both keep their original chain id and their own atom
serial numbering, so a two-body complex comes out looking like this::

    ATOM      1  N   ALA A   1   ...   <- receptor starts
    ...
    ATOM     47  O   GLY A   6   ...   <- receptor ends
    ATOM      1  N   LEU A   1   ...   <- peptide starts, serial RESTARTS
    ...
    ATOM     44  O   GLY A   6   ...

That file is not valid PDB and is actively harmful downstream:

* ``A:1`` is both ``ALA`` (receptor) and ``LEU`` (peptide), so any parser that
  keys residues on (chain, resSeq) silently collapses or overwrites atoms.
* Rosetta FlexPepDock identifies the binding partners *by chain* --
  ``-receptor_chain`` defaults to the first chain and ``-peptide_chain`` to the
  second -- so a single-chain complex gives it no peptide to refine.
* RMSD clustering cannot separate "peptide RMSD" from whole-complex RMSD
  without knowing which atoms are the peptide.
* There is no ``TER`` record, so the receptor's C-terminus and the peptide's
  N-terminus look chemically bonded.

:func:`normalize_complex` rewrites the file with the receptor as one chain
followed by the peptide as a second chain, continuous atom serials and proper
``TER``/``END`` records.

Receptor residue numbers are deliberately preserved: binding-site restraints
are expressed against them (e.g. ``A:3``), so renumbering would break the link
between a job's requested binding site and the structure it refers to. The
peptide keeps its own residue numbers too, which is unambiguous because it now
carries a different chain id.
"""

from pathlib import Path
from typing import Optional, Union

# PDB column layout (0-indexed slices) per the PDB 3.30 format specification.
_SERIAL = slice(6, 11)
_CHAIN_ID = 21
_RES_SEQ = slice(22, 26)

_COORD_RECORDS = ("ATOM", "HETATM")


class PDBFormatError(Exception):
    """Raised when a PDB file cannot be interpreted."""


def _is_coord_record(line: str) -> bool:
    return line.startswith(_COORD_RECORDS)


def _atom_serial(line: str) -> Optional[int]:
    try:
        return int(line[_SERIAL])
    except (ValueError, IndexError):
        return None


def _set_chain_and_serial(line: str, chain_id: str, serial: int) -> str:
    """Return ``line`` with its chain id and atom serial replaced."""
    # Pad short lines so the fixed-column edits below cannot silently truncate
    # a record that was written without trailing element/charge columns.
    padded = line.rstrip("\n").ljust(80)
    return (padded[:6] + f"{serial:>5}" + padded[11:_CHAIN_ID] + chain_id + padded[_CHAIN_ID + 1 :]).rstrip() + "\n"


def find_concatenation_boundary(lines: list[str]) -> Optional[int]:
    """
    Locate where a concatenated complex switches from receptor to peptide.

    Returns the index into ``lines`` of the peptide's first coordinate record,
    detected by the atom serial number failing to increase. Returns ``None``
    when no such reset exists (the file is already a single ascending block).
    """
    previous_serial = None
    for index, line in enumerate(lines):
        if not _is_coord_record(line):
            continue
        serial = _atom_serial(line)
        if serial is None:
            continue
        if previous_serial is not None and serial <= previous_serial:
            return index
        previous_serial = serial
    return None


def _ter_record(serial: int, previous_atom: str) -> str:
    """Build a TER record that closes the chain ``previous_atom`` belongs to."""
    padded = previous_atom.rstrip("\n").ljust(80)
    return (
        "TER   " + f"{serial:>5}" + " " * 6 + padded[17:20] + " " + padded[_CHAIN_ID] + padded[_RES_SEQ]
    ).rstrip() + "\n"


def normalize_complex(
    source: Union[str, Path],
    dest: Union[str, Path],
    receptor_atom_count: Optional[int] = None,
    receptor_chain: str = "A",
    peptide_chain: str = "B",
) -> dict:
    """
    Rewrite a receptor+peptide complex as a valid two-chain PDB file.

    Args:
        source: Concatenated complex, e.g. LightDock's ``top_1.pdb``.
        dest: Output path. May be the same file as ``source``.
        receptor_atom_count: Number of leading coordinate records that belong
            to the receptor. Pass this whenever the count is known (the
            adapters do) -- it is exact. When omitted the split is inferred
            from the atom-serial reset, which is how ``lgd_top.py`` output
            happens to be detectable but is a heuristic.
        receptor_chain: Chain id to assign to the receptor.
        peptide_chain: Chain id to assign to the peptide.

    Returns:
        Dict with ``receptor_atoms``, ``peptide_atoms`` and ``total_atoms``.

    Raises:
        PDBFormatError: If the file has no coordinates, or the receptor and
            peptide cannot be told apart.
    """
    source = Path(source)
    dest = Path(dest)

    raw_lines = source.read_text().splitlines(keepends=True)
    coord_lines = [line for line in raw_lines if _is_coord_record(line)]
    if not coord_lines:
        raise PDBFormatError(f"No ATOM/HETATM records in {source}")

    if receptor_atom_count is not None:
        if not 0 < receptor_atom_count < len(coord_lines):
            raise PDBFormatError(
                f"receptor_atom_count={receptor_atom_count} is not a valid split for "
                f"{source}, which holds {len(coord_lines)} coordinate records"
            )
        split_at = receptor_atom_count
    else:
        boundary = find_concatenation_boundary(raw_lines)
        if boundary is None:
            raise PDBFormatError(
                f"Could not tell the receptor from the peptide in {source}: the atom "
                "serials ascend continuously, so there is no detectable boundary. "
                "Pass receptor_atom_count explicitly."
            )
        split_at = sum(1 for line in raw_lines[:boundary] if _is_coord_record(line))

    receptor_lines = coord_lines[:split_at]
    peptide_lines = coord_lines[split_at:]
    if not receptor_lines or not peptide_lines:
        raise PDBFormatError(
            f"Complex {source} did not split into two non-empty chains "
            f"(receptor={len(receptor_lines)}, peptide={len(peptide_lines)})"
        )

    out: list[str] = []
    serial = 0
    for chain_id, block in ((receptor_chain, receptor_lines), (peptide_chain, peptide_lines)):
        for line in block:
            serial += 1
            out.append(_set_chain_and_serial(line, chain_id, serial))
        serial += 1  # TER consumes a serial number, per the PDB spec.
        out.append(_ter_record(serial, out[-1]))
    out.append("END\n")

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("".join(out))

    return {
        "receptor_atoms": len(receptor_lines),
        "peptide_atoms": len(peptide_lines),
        "total_atoms": len(coord_lines),
    }


_ATOM_NAME = slice(12, 16)
_RES_NAME = slice(17, 20)
_ELEMENT = slice(76, 78)

# The 20 standard amino acids, three-letter codes. DFIRE scores only these;
# ions, ligands, nucleotides and water (HETATM residues) abort the whole run.
_STANDARD_AA_3 = frozenset(
    {
        "ALA",
        "ARG",
        "ASN",
        "ASP",
        "CYS",
        "GLN",
        "GLU",
        "GLY",
        "HIS",
        "ILE",
        "LEU",
        "LYS",
        "MET",
        "PHE",
        "PRO",
        "SER",
        "THR",
        "TRP",
        "TYR",
        "VAL",
    }
)


def is_hydrogen(line: str) -> bool:
    """
    Report whether a coordinate record is a hydrogen (or deuterium).

    The element column (77-78) is authoritative when present; it also keeps
    mercury (``HG``) from being mistaken for a hydrogen. Otherwise the atom
    name is used, after stripping any leading digit -- PDB names hydrogens both
    as ``HB2`` and as ``1HB``, and missing the numeric-prefixed form is exactly
    how LightDock's own ``--noh`` flag lets hydrogens through.
    """
    element = line[_ELEMENT].strip().upper() if len(line) >= 78 else ""
    if element:
        return element in ("H", "D")

    name = line[_ATOM_NAME].strip().lstrip("0123456789")
    return name[:1].upper() in ("H", "D")


def strip_for_dfire(
    source: Union[str, Path],
    dest: Union[str, Path],
    remove_hydrogens: bool = True,
    remove_oxt: bool = True,
    remove_nonstandard: bool = True,
) -> dict:
    """
    Write ``source`` to ``dest`` with the atoms DFIRE cannot score removed.

    LightDock's default DFIRE scoring function aborts the whole run on atoms it
    reports as "DFIRE only supports standard aminoacids without hydrogens":

    * **hydrogens** -- which rules out most real inputs: MD snapshots, NMR
      models, and anything Rosetta builds all carry explicit hydrogens;
    * **OXT**, the second C-terminal carboxyl oxygen, which Rosetta adds;
    * **non-standard residues** -- ions (e.g. ``MG``), ligands/nucleotides
      (e.g. ``ANP``) and water (``HOH``). These are extremely common in RCSB
      structures (a metal in the active site, a bound cofactor), and a single
      one aborts the whole docking run with ``NotSupportedInScoringError``.

    LightDock offers ``--noh`` and ``--noxt`` but no flag that drops arbitrary
    heteroatoms, and ``--noh`` even misses numeric-prefixed hydrogen names
    (``1H``, ``2H``). Stripping here is reliable.

    Only the engine's working copy is stripped -- the prepared receptor and
    peptide artifacts keep every atom (ligand context included), since Rosetta
    refinement wants the hydrogens (and rebuilds any that are missing).

    ANISOU (anisotropic B-factor) records are dropped: they carry no coordinates
    the engine needs and would otherwise leave stale metadata for removed atoms.

    Atom serials are renumbered so the output stays contiguous.

    Returns a dict with ``kept``, ``removed``, ``removed_hydrogens``,
    ``removed_oxt``, ``removed_nonstandard`` and ``total``.
    """
    source = Path(source)
    dest = Path(dest)

    out: list[str] = []
    kept = 0
    removed_hydrogens = 0
    removed_oxt = 0
    removed_nonstandard = 0
    serial = 0

    for line in source.read_text().splitlines(keepends=True):
        # ANISOU records are per-atom metadata, not coordinates; the engine does
        # not need them and keeping them for removed atoms would be stale.
        if line.startswith("ANISOU"):
            continue

        if not _is_coord_record(line):
            out.append(line)
            continue

        if remove_nonstandard and line[_RES_NAME].strip().upper() not in _STANDARD_AA_3:
            removed_nonstandard += 1
            continue
        if remove_hydrogens and is_hydrogen(line):
            removed_hydrogens += 1
            continue
        if remove_oxt and line[_ATOM_NAME].strip().upper() == "OXT":
            removed_oxt += 1
            continue

        serial += 1
        kept += 1
        padded = line.rstrip("\n").ljust(80)
        out.append((padded[:6] + f"{serial:>5}" + padded[11:]).rstrip() + "\n")

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("".join(out))

    removed = removed_hydrogens + removed_oxt + removed_nonstandard
    return {
        "kept": kept,
        "removed": removed,
        "removed_hydrogens": removed_hydrogens,
        "removed_oxt": removed_oxt,
        "removed_nonstandard": removed_nonstandard,
        "total": kept + removed,
    }


def count_atoms(pdb_file: Union[str, Path]) -> int:
    """Count ATOM/HETATM records in a PDB file."""
    return sum(1 for line in Path(pdb_file).read_text().splitlines() if _is_coord_record(line))


def count_ca(pdb_file: Union[str, Path]) -> int:
    """
    Count C-alpha atoms in a PDB file -- one per standard amino-acid residue.

    LightDock's ANM builds its elastic network from CA atoms (one node per
    residue), so this is the residue count that bounds how many non-trivial
    normal modes exist (3N-6). Used to clamp the requested ANM mode count for
    short peptides, where asking for more modes than exist makes ProDy fail.
    """
    return sum(
        1
        for line in Path(pdb_file).read_text().splitlines()
        if _is_coord_record(line) and line[_ATOM_NAME].strip().upper() == "CA"
    )


def chain_ids(pdb_file: Union[str, Path]) -> list[str]:
    """Return the distinct chain ids in a PDB file, in order of appearance."""
    seen: list[str] = []
    for line in Path(pdb_file).read_text().splitlines():
        if not _is_coord_record(line):
            continue
        chain = line[_CHAIN_ID] if len(line) > _CHAIN_ID else " "
        if chain not in seen:
            seen.append(chain)
    return seen
