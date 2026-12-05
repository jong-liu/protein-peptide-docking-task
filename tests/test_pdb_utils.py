"""Tests for PDB complex normalization."""

import pytest

from peptide_docking.pdb_utils import (
    PDBFormatError,
    chain_ids,
    count_atoms,
    find_concatenation_boundary,
    normalize_complex,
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
