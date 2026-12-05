"""
Tests for the FlexPepDock refinement adapter.

These cover the adapter's own logic -- environment discovery, input repair,
score parsing, consensus and the skip contract -- without invoking Rosetta.
The real protocol is exercised separately by an end-to-end run, because a
PyRosetta refinement takes minutes per decoy.
"""

import json

import pytest

from peptide_docking.adapters.flexpeptide import (
    RECOMMENDED_DECOYS_PER_POSE,
    FlexPepDockError,
    FlexPepDockRunner,
    ScoreParser,
    find_driver_script,
    find_rosetta_python,
    run_flexpeptide_refinement,
)
from peptide_docking.pdb_utils import chain_ids
from peptide_docking.schema import RefinementConfig

RECEPTOR_PDB = """\
ATOM      1  N   ALA A   1      -2.362   4.101  -0.366  1.00  0.00           N
ATOM      2  CA  ALA A   1      -2.069   3.109  -1.429  1.00  0.00           C
ATOM      3  C   ALA A   1      -0.578   2.897  -1.708  1.00  0.00           C
"""

PEPTIDE_PDB = """\
ATOM      1  N   LEU A   1      13.724  -6.833   7.331  1.00  0.00           N
ATOM      2  CA  LEU A   1      14.251  -6.489   6.015  1.00  0.00           C
"""


@pytest.fixture
def inputs(tmp_path):
    receptor = tmp_path / "receptor_prepared.pdb"
    peptide = tmp_path / "peptide_prepared.pdb"
    receptor.write_text(RECEPTOR_PDB)
    peptide.write_text(PEPTIDE_PDB)
    return receptor, peptide


@pytest.fixture
def runner(inputs, tmp_path):
    receptor, peptide = inputs
    return FlexPepDockRunner(
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(decoys_per_pose=1, max_workers=1),
        working_dir=tmp_path / "flexpeptide",
    )


# -- construction / validation --------------------------------------------


def test_runner_creates_working_dir(runner, tmp_path):
    assert (tmp_path / "flexpeptide").is_dir()


def test_runner_rejects_missing_receptor(tmp_path, inputs):
    _, peptide = inputs
    with pytest.raises(FlexPepDockError, match="Receptor PDB not found"):
        FlexPepDockRunner(
            receptor_pdb=tmp_path / "nope.pdb",
            peptide_pdb=peptide,
            config=RefinementConfig(),
            working_dir=tmp_path / "wd",
        )


def test_runner_rejects_missing_peptide(tmp_path, inputs):
    receptor, _ = inputs
    with pytest.raises(FlexPepDockError, match="Peptide PDB not found"):
        FlexPepDockRunner(
            receptor_pdb=receptor,
            peptide_pdb=tmp_path / "nope.pdb",
            config=RefinementConfig(),
            working_dir=tmp_path / "wd",
        )


# -- input repair ----------------------------------------------------------


def test_prepare_complex_passes_through_two_chain_input(runner, tmp_path):
    """A complex already split by the LightDock adapter is used as-is."""
    good = tmp_path / "pose_001.pdb"
    good.write_text(
        "ATOM      1  N   ALA A   1      -2.362   4.101  -0.366  1.00  0.00           N\n"
        "TER       2      ALA A   1\n"
        "ATOM      3  N   LEU B   1      13.724  -6.833   7.331  1.00  0.00           N\n"
        "TER       4      LEU B   1\n"
        "END\n"
    )
    assert runner.prepare_complex(good, 1) == good
    assert runner.warnings == []


def test_prepare_complex_repairs_single_chain_input(runner, tmp_path):
    """Raw lgd_top.py output has one chain and must be split before refining."""
    bad = tmp_path / "pose_001.pdb"
    bad.write_text(RECEPTOR_PDB + PEPTIDE_PDB)

    repaired = runner.prepare_complex(bad, 1)

    assert repaired != bad
    assert chain_ids(repaired) == ["A", "B"]
    assert any("single chain" in w for w in runner.warnings)


def test_prepare_complex_reports_unsplittable_input(runner, tmp_path):
    """One chain and no detectable boundary is a hard error, not a silent pass."""
    bad = tmp_path / "pose_001.pdb"
    # Serials ascend continuously and the receptor atom count (3) exceeds the
    # record count, so neither strategy can find a split.
    bad.write_text(
        "ATOM      1  N   ALA A   1      0.000   0.000   0.000  1.00  0.00           N\n"
        "ATOM      2  CA  ALA A   1      1.000   0.000   0.000  1.00  0.00           C\n"
    )
    with pytest.raises(FlexPepDockError, match="could not be split"):
        runner.prepare_complex(bad, 1)


# -- environment discovery -------------------------------------------------


def test_find_driver_script_exists():
    """The driver must ship with the repo, or refinement can never run."""
    script = find_driver_script()
    assert script is not None
    assert script.name == "flexpepdock_refine.py"


def test_check_rosetta_installed_requires_both_parts(runner, monkeypatch):
    monkeypatch.setattr(
        "peptide_docking.adapters.flexpeptide.find_rosetta_python", lambda: None
    )
    assert runner._check_rosetta_installed() is False


def test_require_environment_message_names_install_command(runner, monkeypatch):
    monkeypatch.setattr(
        "peptide_docking.adapters.flexpeptide.find_rosetta_python", lambda: None
    )
    with pytest.raises(FlexPepDockError) as excinfo:
        runner._require_environment()
    message = str(excinfo.value)
    assert ".venv-rosetta" in message
    assert "pip install pyrosetta" in message


def test_find_rosetta_python_honours_override(monkeypatch, tmp_path):
    """An interpreter that cannot import pyrosetta is not accepted."""
    fake = tmp_path / "python"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PYROSETTA_PYTHON", str(fake))
    # Falls through to the other candidates; must not return the fake one.
    assert find_rosetta_python() != fake


# -- skip contract ---------------------------------------------------------


def test_refinement_returns_none_when_rosetta_missing(inputs, tmp_path, monkeypatch):
    receptor, peptide = inputs
    monkeypatch.setattr(
        "peptide_docking.adapters.flexpeptide.find_rosetta_python", lambda: None
    )
    result = run_flexpeptide_refinement(
        input_poses=[],
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(),
        working_dir=tmp_path / "wd",
        skip_if_missing=True,
    )
    assert result is None


def test_refinement_raises_when_rosetta_missing_and_not_skipping(
    inputs, tmp_path, monkeypatch
):
    receptor, peptide = inputs
    monkeypatch.setattr(
        "peptide_docking.adapters.flexpeptide.find_rosetta_python", lambda: None
    )
    with pytest.raises(FlexPepDockError, match="PyRosetta is not available"):
        run_flexpeptide_refinement(
            input_poses=[],
            receptor_pdb=receptor,
            peptide_pdb=peptide,
            config=RefinementConfig(),
            working_dir=tmp_path / "wd",
            skip_if_missing=False,
        )


def test_refinement_warns_about_undersampling(inputs, tmp_path, monkeypatch):
    """A 1-decoy run must say so rather than look like a full refinement."""
    receptor, peptide = inputs
    monkeypatch.setattr(
        FlexPepDockRunner, "_check_rosetta_installed", lambda self: True
    )
    monkeypatch.setattr(
        FlexPepDockRunner, "run_refinement_pipeline", lambda self, poses: []
    )
    result = run_flexpeptide_refinement(
        input_poses=[],
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(decoys_per_pose=1),
        working_dir=tmp_path / "wd",
    )
    assert result is not None
    assert any(str(RECOMMENDED_DECOYS_PER_POSE) in w for w in result["warnings"])


def test_refinement_no_undersampling_warning_at_recommended_count(
    inputs, tmp_path, monkeypatch
):
    receptor, peptide = inputs
    monkeypatch.setattr(
        FlexPepDockRunner, "_check_rosetta_installed", lambda self: True
    )
    monkeypatch.setattr(
        FlexPepDockRunner, "run_refinement_pipeline", lambda self, poses: []
    )
    result = run_flexpeptide_refinement(
        input_poses=[],
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(decoys_per_pose=RECOMMENDED_DECOYS_PER_POSE),
        working_dir=tmp_path / "wd",
    )
    assert result["warnings"] == []


def test_pipeline_rejects_missing_pose(runner, tmp_path):
    with pytest.raises(FlexPepDockError, match="Input pose not found"):
        runner.run_refinement_pipeline([tmp_path / "ghost.pdb"])


def test_pipeline_on_empty_list_returns_empty(runner):
    assert runner.run_refinement_pipeline([]) == []


# -- score parsing ---------------------------------------------------------


def test_parse_score_file_missing_returns_empty(tmp_path):
    parsed = ScoreParser.parse_score_file(tmp_path / "absent.json")
    assert parsed == {
        "file": str(tmp_path / "absent.json"),
        "scores": [],
        "best_score": None,
        "count": 0,
    }


def test_parse_score_file_reads_decoys(tmp_path):
    score_file = tmp_path / "refine.json"
    score_file.write_text(
        json.dumps(
            {
                "decoys": [
                    {"decoy_index": 1, "total_score": 50.038},
                    {"decoy_index": 2, "total_score": 51.311},
                    {"decoy_index": 3, "total_score": 45.498},
                ]
            }
        )
    )
    parsed = ScoreParser.parse_score_file(score_file)
    assert parsed["count"] == 3
    # Rosetta energies are lower-is-better.
    assert parsed["best_score"] == pytest.approx(45.498)
    assert parsed["scores"] == sorted(parsed["scores"])


def test_parse_score_file_rejects_corrupt_json(tmp_path):
    bad = tmp_path / "refine.json"
    bad.write_text("{not json")
    with pytest.raises(FlexPepDockError, match="Failed to parse score file"):
        ScoreParser.parse_score_file(bad)


@pytest.mark.parametrize(
    "method,expected",
    [("mean", 3.0), ("median", 3.0), ("min", 1.0)],
)
def test_consensus_score_methods(method, expected):
    assert ScoreParser.consensus_score([1.0, 3.0, 5.0], method) == pytest.approx(expected)


def test_consensus_score_median_even_count():
    assert ScoreParser.consensus_score([1.0, 2.0, 3.0, 4.0], "median") == pytest.approx(2.5)


def test_consensus_score_empty():
    assert ScoreParser.consensus_score([], "mean") == 0.0


def test_consensus_score_unknown_method():
    with pytest.raises(FlexPepDockError, match="Unknown consensus method"):
        ScoreParser.consensus_score([1.0], "geometric")


# -- real Rosetta protocol -------------------------------------------------

# A genuine two-chain complex: receptor chain A, peptide chain B. Small enough
# that Rosetta refines it in seconds rather than the ~3 CPU-minutes per decoy a
# real complex costs.
TWO_CHAIN_COMPLEX = """\
ATOM      1  N   GLY A   1       0.000   0.000   0.000  1.00  0.00           N
ATOM      2  CA  GLY A   1       1.458   0.000   0.000  1.00  0.00           C
ATOM      3  C   GLY A   1       2.009   1.420   0.000  1.00  0.00           C
ATOM      4  O   GLY A   1       1.251   2.390   0.000  1.00  0.00           O
ATOM      5  N   ALA A   2       3.332   1.552   0.000  1.00  0.00           N
ATOM      6  CA  ALA A   2       4.015   2.836   0.000  1.00  0.00           C
ATOM      7  C   ALA A   2       5.525   2.656   0.000  1.00  0.00           C
ATOM      8  O   ALA A   2       6.036   1.537   0.000  1.00  0.00           O
TER       9      ALA A   2
ATOM     10  N   GLY B   1       2.500   0.000   5.000  1.00  0.00           N
ATOM     11  CA  GLY B   1       3.958   0.000   5.000  1.00  0.00           C
ATOM     12  C   GLY B   1       4.509   1.420   5.000  1.00  0.00           C
ATOM     13  O   GLY B   1       3.751   2.390   5.000  1.00  0.00           O
ATOM     14  N   ALA B   2       5.832   1.552   5.000  1.00  0.00           N
ATOM     15  CA  ALA B   2       6.515   2.836   5.000  1.00  0.00           C
ATOM     16  C   ALA B   2       8.025   2.656   5.000  1.00  0.00           C
ATOM     17  O   ALA B   2       8.536   1.537   5.000  1.00  0.00           O
TER      18      ALA B   2
END
"""

requires_pyrosetta = pytest.mark.skipif(
    find_rosetta_python() is None,
    reason="PyRosetta not installed; see .venv-rosetta setup in the adapter docstring",
)


@requires_pyrosetta
def test_real_refinement_produces_genuine_scores(inputs, tmp_path):
    """
    End-to-end check against the actual Rosetta protocol.

    Guards specifically against the adapter regressing to a stub: the refined
    file must differ from the input (Rosetta rebuilds side chains and
    minimises), and the score must be a real number rather than the old
    hardcoded -50.0 placeholder.
    """
    receptor, peptide = inputs
    pose = tmp_path / "pose_001.pdb"
    pose.write_text(TWO_CHAIN_COMPLEX)

    result = run_flexpeptide_refinement(
        input_poses=[pose],
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(decoys_per_pose=2, max_workers=1),
        working_dir=tmp_path / "flexpeptide",
    )

    assert result is not None, "PyRosetta is installed, so refinement must not skip"
    assert result["num_poses"] == 1

    refined = result["refined_poses"][0]
    output = tmp_path / "flexpeptide" / "pose_001_refined.pdb"
    assert output.exists()
    assert refined["output_pdb"] == str(output)

    # Rosetta rebuilt the structure: side-chain atoms the input lacked.
    assert output.read_text() != pose.read_text()
    assert chain_ids(output) == ["A", "B"]

    # A real energy, not the stub's -50.0 sentinel.
    assert isinstance(refined["score"], float)
    assert refined["score"] != -50.0
    assert refined["interface_score"] is not None

    # Both decoys ran and the best one was selected.
    assert refined["num_decoys"] == 2
    assert len(refined["all_decoy_scores"]) == 2
    assert refined["score"] == min(refined["all_decoy_scores"])


@requires_pyrosetta
def test_real_refinement_rejects_single_chain_complex(inputs, tmp_path):
    """The driver must refuse a complex with no separable peptide."""
    receptor, peptide = inputs
    runner = FlexPepDockRunner(
        receptor_pdb=receptor,
        peptide_pdb=peptide,
        config=RefinementConfig(decoys_per_pose=1, max_workers=1),
        working_dir=tmp_path / "flexpeptide",
    )
    single = tmp_path / "single.pdb"
    single.write_text(
        "ATOM      1  N   GLY A   1       0.000   0.000   0.000  1.00  0.00           N\n"
        "ATOM      2  CA  GLY A   1       1.458   0.000   0.000  1.00  0.00           C\n"
        "TER       3      GLY A   1\n"
        "END\n"
    )
    with pytest.raises(FlexPepDockError):
        runner.refine_pose(single, 1)
