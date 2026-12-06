"""Tests for PDB complex normalization."""

import pytest

from peptide_docking.pdb_utils import (
    PDBFormatError,
    chain_ids,
    count_atoms,
    find_concatenation_boundary,
    is_hydrogen,
    normalize_complex,
    strip_for_dfire,
)

# A two-body complex shaped exactly like lgd_top.py output: both partners in
# chain A, the peptide's atom serials restarting at 1, no TER record.
CONCATENATED_COMPLEX = """\
ATOM      1  N   ALA A   1      -2.362   4.101  -0.366  1.00  0.00           N
ATOM      2  CA  ALA A   1      -2.069   3.109  -1.429  1.00  0.00           C
ATOM      3  C   ALA A   1      -0.578   2.897  -1.708  1.00  0.00           C
ATOM      1  N   LEU A   1      13.724  -6.833   7.331  1.00  0.00           N
ATOM      2  CA  LEU A   1      14.251  -6.489   6.015  1.00  0.00           C
"""


@pytest.fixture
def complex_pdb(tmp_path):
    path = tmp_path / "complex.pdb"
    path.write_text(CONCATENATED_COMPLEX)
    return path


def test_count_atoms(complex_pdb):
    assert count_atoms(complex_pdb) == 5


def test_chain_ids_before_normalization(complex_pdb):
    assert chain_ids(complex_pdb) == ["A"]


def test_find_boundary_detects_serial_reset(complex_pdb):
    lines = complex_pdb.read_text().splitlines(keepends=True)
    # The peptide's first record is the 4th line (index 3).
    assert find_concatenation_boundary(lines) == 3


def test_find_boundary_returns_none_when_ascending():
    lines = [
        "ATOM      1  N   ALA A   1      0.0 0.0 0.0\n",
        "ATOM      2  CA  ALA A   1      0.0 0.0 0.0\n",
    ]
    assert find_concatenation_boundary(lines) is None


def test_normalize_splits_into_two_chains(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    stats = normalize_complex(complex_pdb, out, receptor_atom_count=3)

    assert stats == {"receptor_atoms": 3, "peptide_atoms": 2, "total_atoms": 5}
    assert chain_ids(out) == ["A", "B"]
    assert count_atoms(out) == 5


def test_normalize_renumbers_serials_continuously(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    normalize_complex(complex_pdb, out, receptor_atom_count=3)

    serials = [
        int(line[6:11])
        for line in out.read_text().splitlines()
        if line.startswith("ATOM")
    ]
    # TER consumes serial 4, so the peptide continues at 5.
    assert serials == [1, 2, 3, 5, 6]


def test_normalize_adds_ter_and_end(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    normalize_complex(complex_pdb, out, receptor_atom_count=3)

    lines = out.read_text().splitlines()
    assert sum(1 for line in lines if line.startswith("TER")) == 2
    assert lines[-1] == "END"


def test_normalize_preserves_coordinates(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    normalize_complex(complex_pdb, out, receptor_atom_count=3)

    coords = [
        line[30:54]
        for line in out.read_text().splitlines()
        if line.startswith("ATOM")
    ]
    assert coords[0].split() == ["-2.362", "4.101", "-0.366"]
    assert coords[3].split() == ["13.724", "-6.833", "7.331"]


def test_normalize_preserves_receptor_residue_numbers(complex_pdb, tmp_path):
    """Binding-site restraints reference receptor residue numbers."""
    out = tmp_path / "norm.pdb"
    normalize_complex(complex_pdb, out, receptor_atom_count=3)

    receptor = [
        line
        for line in out.read_text().splitlines()
        if line.startswith("ATOM") and line[21] == "A"
    ]
    assert all(line[22:26].strip() == "1" for line in receptor)
    assert all(line[17:20] == "ALA" for line in receptor)


def test_normalize_infers_boundary_without_atom_count(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    stats = normalize_complex(complex_pdb, out)
    assert stats["receptor_atoms"] == 3
    assert chain_ids(out) == ["A", "B"]


def test_normalize_in_place(complex_pdb):
    normalize_complex(complex_pdb, complex_pdb, receptor_atom_count=3)
    assert chain_ids(complex_pdb) == ["A", "B"]


def test_normalize_custom_chain_ids(complex_pdb, tmp_path):
    out = tmp_path / "norm.pdb"
    normalize_complex(
        complex_pdb, out, receptor_atom_count=3, receptor_chain="R", peptide_chain="P"
    )
    assert chain_ids(out) == ["R", "P"]


def test_normalize_rejects_empty_file(tmp_path):
    empty = tmp_path / "empty.pdb"
    empty.write_text("REMARK nothing here\n")
    with pytest.raises(PDBFormatError, match="No ATOM/HETATM"):
        normalize_complex(empty, tmp_path / "out.pdb")


def test_normalize_rejects_undetectable_boundary(tmp_path):
    """A continuously numbered file cannot be split by inference."""
    single = tmp_path / "single.pdb"
    single.write_text(
        "ATOM      1  N   ALA A   1      0.000   0.000   0.000  1.00  0.00           N\n"
        "ATOM      2  CA  ALA A   1      1.000   0.000   0.000  1.00  0.00           C\n"
    )
    with pytest.raises(PDBFormatError, match="no detectable boundary"):
        normalize_complex(single, tmp_path / "out.pdb")


def test_normalize_rejects_out_of_range_atom_count(complex_pdb, tmp_path):
    with pytest.raises(PDBFormatError, match="not a valid split"):
        normalize_complex(complex_pdb, tmp_path / "out.pdb", receptor_atom_count=5)


# -- DFIRE atom stripping --------------------------------------------------

# Atoms LightDock's DFIRE scoring function aborts on, in the forms that
# actually occur: element-column hydrogens, a numeric-prefixed hydrogen name
# (which LightDock's own --noh flag fails to catch), and OXT.
DFIRE_PROBLEM_PDB = """\
ATOM      1  N   LEU B   1      13.724  -6.833   7.331  1.00  0.00           N
ATOM      2  CA  LEU B   1      14.251  -6.489   6.015  1.00  0.00           C
ATOM      3 1H   LEU B   1      13.100  -7.600   7.400  1.00  0.00           H
ATOM      4 2H   LEU B   1      13.200  -6.100   7.800  1.00  0.00           H
ATOM      5  HA  LEU B   1      14.800  -7.300   5.600  1.00  0.00           H
ATOM      6  C   GLY B   2      15.023  -5.454   5.134  1.00  0.00           C
ATOM      7  O   GLY B   2      16.132  -5.070   5.343  1.00  0.00           O
ATOM      8  OXT GLY B   2      14.700  -4.757   4.048  1.00  0.00           O
"""


@pytest.mark.parametrize(
    "line,expected",
    [
        ("ATOM      3 1H   LEU B   1      0.0 0.0 0.0  1.00  0.00           H", True),
        ("ATOM      5  HA  LEU B   1      0.0 0.0 0.0  1.00  0.00           H", True),
        ("ATOM      1  N   LEU B   1      0.0 0.0 0.0  1.00  0.00           N", False),
        ("ATOM      2  CA  LEU B   1      0.0 0.0 0.0  1.00  0.00           C", False),
        # No element column: fall back to the atom name.
        ("ATOM      3 1HB  LEU B   1      0.0 0.0 0.0", True),
        ("ATOM      3  HG2 LEU B   1      0.0 0.0 0.0", True),
        ("ATOM      3  CA  LEU B   1      0.0 0.0 0.0", False),
    ],
)
def test_is_hydrogen(line, expected):
    assert is_hydrogen(line) is expected


def _pdb_line(atom_name: str, element: str, record: str = "HETATM") -> str:
    """Build a column-correct PDB record (element occupies columns 77-78)."""
    line = (
        f"{record:<6}"
        f"{1000:>5} "
        f"{atom_name:<4}"
        f"{'':1}"
        f"{'HG ':<3} "
        f"{'A'}"
        f"{200:>4}"
        f"{'':4}"
        f"{0.0:>8.3f}{0.0:>8.3f}{0.0:>8.3f}"
        f"{1.0:>6.2f}{0.0:>6.2f}"
        f"{'':10}"
        f"{element:>2}"
    )
    assert len(line) == 78, len(line)
    return line


def test_is_hydrogen_does_not_misread_mercury():
    """The element column keeps HG (mercury) from looking like a hydrogen."""
    assert is_hydrogen(_pdb_line("HG", "HG")) is False


def test_is_hydrogen_trusts_element_over_name():
    assert is_hydrogen(_pdb_line("HG", " H")) is True
    assert is_hydrogen(_pdb_line("CA", " C")) is False


def test_is_hydrogen_name_fallback_is_ambiguous_for_mercury():
    """
    Documents a known limitation of the no-element-column fallback.

    Without an element column there is nothing to distinguish mercury's "HG"
    from a hydrogen, so it is treated as hydrogen. Acceptable here: protein
    docking inputs carrying bare Hg *and* omitting the element column do not
    occur in practice, and the consequence is only that LightDock's working
    copy loses an atom DFIRE could not score anyway.
    """
    assert is_hydrogen("ATOM      1 HG    HG A 200       0.0 0.0 0.0") is True


@pytest.fixture
def dfire_pdb(tmp_path):
    path = tmp_path / "peptide.pdb"
    path.write_text(DFIRE_PROBLEM_PDB)
    return path


def test_strip_for_dfire_removes_hydrogens_and_oxt(dfire_pdb, tmp_path):
    out = tmp_path / "stripped.pdb"
    stats = strip_for_dfire(dfire_pdb, out)

    assert stats["removed_hydrogens"] == 3
    assert stats["removed_oxt"] == 1
    assert stats["kept"] == 4
    assert stats["total"] == 8


def test_strip_for_dfire_catches_numeric_prefixed_hydrogens(dfire_pdb, tmp_path):
    """LightDock's own --noh misses 1H/2H; this must not."""
    out = tmp_path / "stripped.pdb"
    strip_for_dfire(dfire_pdb, out)

    names = [
        line[12:16].strip()
        for line in out.read_text().splitlines()
        if line.startswith("ATOM")
    ]
    assert "1H" not in names
    assert "2H" not in names
    assert names == ["N", "CA", "C", "O"]


def test_strip_for_dfire_renumbers_serials(dfire_pdb, tmp_path):
    out = tmp_path / "stripped.pdb"
    strip_for_dfire(dfire_pdb, out)

    serials = [
        int(line[6:11])
        for line in out.read_text().splitlines()
        if line.startswith("ATOM")
    ]
    assert serials == [1, 2, 3, 4]


def test_strip_for_dfire_can_keep_oxt(dfire_pdb, tmp_path):
    out = tmp_path / "stripped.pdb"
    stats = strip_for_dfire(dfire_pdb, out, remove_oxt=False)
    assert stats["removed_oxt"] == 0
    assert "OXT" in out.read_text()


def test_strip_for_dfire_can_keep_hydrogens(dfire_pdb, tmp_path):
    out = tmp_path / "stripped.pdb"
    stats = strip_for_dfire(dfire_pdb, out, remove_hydrogens=False)
    assert stats["removed_hydrogens"] == 0
    assert stats["removed_oxt"] == 1


def test_strip_for_dfire_is_noop_on_heavy_atom_file(tmp_path):
    """A file already free of hydrogens and OXT must pass through unchanged."""
    src = tmp_path / "clean.pdb"
    src.write_text(CONCATENATED_COMPLEX)
    out = tmp_path / "stripped.pdb"
    stats = strip_for_dfire(src, out)
    assert stats["removed"] == 0
    assert count_atoms(out) == count_atoms(src)


def test_strip_for_dfire_preserves_non_coordinate_records(dfire_pdb, tmp_path):
    src = tmp_path / "with_header.pdb"
    src.write_text("HEADER    TEST\n" + DFIRE_PROBLEM_PDB + "END\n")
    out = tmp_path / "stripped.pdb"
    strip_for_dfire(src, out)

    text = out.read_text()
    assert text.startswith("HEADER    TEST")
    assert text.rstrip().endswith("END")


def test_normalize_handles_short_lines(tmp_path):
    """Records written without element/charge columns must not be truncated."""
    short = tmp_path / "short.pdb"
    short.write_text(
        "ATOM      1  N   ALA A   1      -2.362   4.101  -0.366\n"
        "ATOM      1  N   LEU A   1      13.724  -6.833   7.331\n"
    )
    out = tmp_path / "out.pdb"
    normalize_complex(short, out, receptor_atom_count=1)
    assert chain_ids(out) == ["A", "B"]
    lines = [line for line in out.read_text().splitlines() if line.startswith("ATOM")]
    assert lines[1][30:54].split() == ["13.724", "-6.833", "7.331"]
