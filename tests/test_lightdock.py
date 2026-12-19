"""
Unit tests for LightDock adapter and docking stages.
"""

import json
import tempfile
from pathlib import Path

import pytest

from peptide_docking.adapters import peptide as peptide_adapter
from peptide_docking.adapters.lightdock import LightDockError, LightDockRunner
from peptide_docking.adapters.peptide import PeptidePreparationError, PeptideStructure, prepare_peptide
from peptide_docking.dag import ExecutionContext, LightDockStage, PeptidePrepStage
from peptide_docking.manifest import ManifestRecord
from peptide_docking.schema import DockingConfig, JobRequest


class TestPeptideStructure:
    """Tests for PeptideStructure class."""

    def test_load_peptide_success(self):
        """Load valid peptide PDB."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        assert peptide.pdb_path == pdb_path
        assert peptide.has_chain("B")
        assert not peptide.has_chain("A")

    def test_load_peptide_missing_file(self):
        """Fail on missing peptide PDB."""
        pdb_path = Path("/nonexistent/peptide.pdb")

        with pytest.raises(PeptidePreparationError, match="not found"):
            PeptideStructure(pdb_path)

    def test_get_peptide_length(self):
        """Get residue count for peptide."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        assert peptide.get_chain_length("B") == 3  # 3 residues in test peptide

    def test_write_peptide(self):
        """Write peptide to output file."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        peptide = PeptideStructure(pdb_path)

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "peptide_out.pdb"
            peptide.write(output_path)

            assert output_path.exists()
            assert output_path.stat().st_size > 0


# A two-chain peptide upload: chain C is the peptide, chain A is noise to drop.
_TWO_CHAIN_PEPTIDE = """\
ATOM      1  N   GLY A   1       0.000   0.000   0.000  1.00  0.00           N
ATOM      2  CA  GLY A   1       1.400   0.000   0.000  1.00  0.00           C
ATOM      3  N   ALA C   1       5.000   0.000   0.000  1.00  0.00           N
ATOM      4  CA  ALA C   1       6.400   0.000   0.000  1.00  0.00           C
ATOM      5  N   LEU C   2       9.000   0.000   0.000  1.00  0.00           N
ATOM      6  CA  LEU C   2      10.400   0.000   0.000  1.00  0.00           C
TER
END
"""


class TestPreparePeptideUpload:
    """prepare_peptide isolates the chosen chain of an upload and relabels it B."""

    def test_extract_and_relabel_to_b(self, tmp_path):
        src = tmp_path / "upload.pdb"
        src.write_text(_TWO_CHAIN_PEPTIDE)
        out = tmp_path / "peptide_prepared.pdb"

        peptide = prepare_peptide(
            source_pdb=src,
            sequence=None,
            output_path=out,
            extract_chain="C",
            relabel_chain="B",
            validate_chain="B",
        )

        # Only the chosen chain survives, now labeled B.
        assert peptide.has_chain("B")
        assert not peptide.has_chain("A")
        assert not peptide.has_chain("C")
        assert peptide.get_chain_length("B") == 2  # ALA + LEU
        # Chain A's atoms were dropped entirely.
        assert " A   " not in out.read_text().replace("ALA", "")

    def test_extract_missing_chain_fails_loudly(self, tmp_path):
        src = tmp_path / "upload.pdb"
        src.write_text(_TWO_CHAIN_PEPTIDE)
        out = tmp_path / "peptide_prepared.pdb"

        with pytest.raises(PeptidePreparationError, match="No atoms found for peptide chain Z"):
            prepare_peptide(
                source_pdb=src,
                sequence=None,
                output_path=out,
                extract_chain="Z",
                relabel_chain="B",
                validate_chain="B",
            )


# A minimal, valid chain-B peptide the builder stubs emit so prepare_peptide's
# load-and-validate step passes without running real ESMFold/PeptideBuilder.
_MINI_B_PDB = """\
ATOM      1  N   GLY B   1       0.000   0.000   0.000  1.00  0.00           N
ATOM      2  CA  GLY B   1       1.400   0.000   0.000  1.00  0.00           C
END
"""


def _make_stub(calls, label, builder, method, *, extra=None, fail=False):
    """Build a stand-in for a sequence builder that records that it ran."""

    def stub(sequence, output_path, chain_id="B", json_out=None):
        calls.append(label)
        if fail:
            raise PeptidePreparationError(f"{label} unavailable in this environment")
        Path(output_path).write_text(_MINI_B_PDB)
        if json_out is not None:
            summary = {"sequence": sequence, "chain": chain_id, "builder": builder, "method": method}
            if extra:
                summary.update(extra)
            Path(json_out).write_text(json.dumps(summary))

    return stub


class TestPeptideStructureMethod:
    """Sequence prep dispatches to the chosen method and falls back cleanly."""

    def test_extended_uses_builder_only(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence",
            _make_stub(calls, "builder", "PeptideBuilder", "extended"),
        )
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence_esmfold",
            _make_stub(calls, "esmfold", "ESMFold", "esmfold"),
        )
        out = tmp_path / "peptide_prepared.pdb"

        peptide = prepare_peptide(
            source_pdb=None, sequence="GAGA", output_path=out, validate_chain="B", structure_method="extended"
        )

        assert calls == ["builder"]
        assert peptide.has_chain("B")
        assert json.loads(out.with_suffix(".json").read_text())["builder"] == "PeptideBuilder"

    def test_esmfold_method_uses_esmfold_only(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence",
            _make_stub(calls, "builder", "PeptideBuilder", "extended"),
        )
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence_esmfold",
            _make_stub(calls, "esmfold", "ESMFold", "esmfold", extra={"mean_plddt": 70.0}),
        )
        out = tmp_path / "peptide_prepared.pdb"

        prepare_peptide(
            source_pdb=None, sequence="GAGA", output_path=out, validate_chain="B", structure_method="esmfold"
        )

        assert calls == ["esmfold"]
        meta = json.loads(out.with_suffix(".json").read_text())
        assert meta["method"] == "esmfold"
        assert "fallback_from" not in meta

    def test_auto_prefers_esmfold_when_available(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence",
            _make_stub(calls, "builder", "PeptideBuilder", "extended"),
        )
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence_esmfold",
            _make_stub(calls, "esmfold", "ESMFold", "esmfold"),
        )
        out = tmp_path / "peptide_prepared.pdb"

        prepare_peptide(source_pdb=None, sequence="GAGA", output_path=out, validate_chain="B", structure_method="auto")

        assert calls == ["esmfold"]
        assert "fallback_from" not in json.loads(out.with_suffix(".json").read_text())

    def test_auto_falls_back_to_builder_when_esmfold_fails(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence",
            _make_stub(calls, "builder", "PeptideBuilder", "extended"),
        )
        monkeypatch.setattr(
            peptide_adapter,
            "prepare_peptide_from_sequence_esmfold",
            _make_stub(calls, "esmfold", "ESMFold", "esmfold", fail=True),
        )
        out = tmp_path / "peptide_prepared.pdb"

        peptide = prepare_peptide(
            source_pdb=None, sequence="GAGA", output_path=out, validate_chain="B", structure_method="auto"
        )

        # ESMFold was tried first, then the builder produced the structure.
        assert calls == ["esmfold", "builder"]
        assert peptide.has_chain("B")
        meta = json.loads(out.with_suffix(".json").read_text())
        assert meta["builder"] == "PeptideBuilder"
        assert meta["fallback_from"] == "esmfold"
        assert "unavailable" in meta["fallback_reason"]


class TestLightDockRunner:
    """Tests for LightDockRunner class."""

    def test_init_missing_receptor(self, tmp_path):
        """Fail if receptor PDB doesn't exist."""
        receptor_path = Path("/nonexistent/receptor.pdb")
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        with pytest.raises(LightDockError, match="not found"):
            LightDockRunner(receptor_path, peptide_path, config, tmp_path)

    def test_init_missing_peptide(self, tmp_path):
        """Fail if peptide PDB doesn't exist."""
        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path("/nonexistent/peptide.pdb")
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        with pytest.raises(LightDockError, match="not found"):
            LightDockRunner(receptor_path, peptide_path, config, tmp_path)

    def test_init_invalid_config(self, tmp_path):
        """Fail if docking config invalid (Pydantic validation)."""
        from pydantic import ValidationError

        # Pydantic validates config at schema level
        with pytest.raises(ValidationError, match="Input should be greater"):
            DockingConfig(swarms=0, glowworms=20, steps=50)  # Invalid: swarms=0

    def test_init_success(self, tmp_path):
        """Successfully initialize LightDockRunner."""
        receptor_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=10, glowworms=20, steps=50)

        runner = LightDockRunner(receptor_path, peptide_path, config, tmp_path)
        assert runner.working_dir.exists()


class TestSetupArguments:
    """Tests for the lightdock3_setup.py argument construction (ANM + seeds).

    These assert on _build_setup_args / _anm_ligand_modes directly: they are
    pure and need no installed engine. The test peptide fixture has 3 residues,
    so its ANM mode ceiling is 3*3 - 6 = 3.
    """

    @staticmethod
    def _runner(tmp_path, **docking_overrides):
        receptor = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=2, glowworms=3, steps=5, **docking_overrides)
        return LightDockRunner(receptor, peptide, config, tmp_path)

    def test_anm_enabled_by_default(self, tmp_path):
        """A default peptide run enables ANM backbone flexibility.

        Both fixtures have 3 CA atoms, so the 10-mode default clamps to the
        3*3-6 = 3 modes such a tiny structure supports -- for both partners.
        """
        runner = self._runner(tmp_path, seed=42)
        args = runner._build_setup_args(None)

        assert "-anm" in args
        assert args[args.index("-al") + 1] == "3"
        assert args[args.index("-ar") + 1] == "3"
        # Determinism seeds are always passed, ANM seed only with ANM.
        assert args[args.index("--seed_points") + 1] == "42"
        assert args[args.index("--seed_anm") + 1] == "42"

    def test_receptor_anm_not_clamped_when_large_enough(self, tmp_path, monkeypatch):
        """A receptor with plenty of residues keeps the configured mode count."""
        from peptide_docking.adapters import lightdock as ld

        runner = self._runner(tmp_path, anm_rec=10)
        # Pretend the receptor has 100 residues (3*100-6 = 294 >> 10).
        monkeypatch.setattr(ld, "count_ca", lambda pdb: 100)
        assert runner._anm_receptor_modes() == 10

    def test_anm_can_be_disabled(self, tmp_path):
        """use_anm=False falls back to rigid-body docking, seed still fixed."""
        runner = self._runner(tmp_path, use_anm=False, seed=7)
        args = runner._build_setup_args(None)

        assert "-anm" not in args
        assert "-al" not in args
        assert "-ar" not in args
        assert "--seed_anm" not in args
        # Starting-point determinism is independent of ANM.
        assert args[args.index("--seed_points") + 1] == "7"

    def test_anm_modes_clamped_to_short_peptide(self, tmp_path):
        """A 10-mode request is capped at the 3 modes a 3-residue peptide has."""
        runner = self._runner(tmp_path, anm_lig=10)
        assert runner._anm_ligand_modes() == 3
        args = runner._build_setup_args(None)
        assert args[args.index("-al") + 1] == "3"

    def test_anm_modes_respects_smaller_request(self, tmp_path):
        """A request below the ceiling is passed through unchanged."""
        runner = self._runner(tmp_path, anm_lig=2)
        assert runner._anm_ligand_modes() == 2


class TestRunArguments:
    """Tests for the lightdock3.py run invocation."""

    def test_run_passes_gso_seed(self, tmp_path, monkeypatch):
        """run() fixes the GSO seed for a reproducible glowworm search."""
        receptor = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        config = DockingConfig(swarms=2, glowworms=3, steps=5, seed=123)
        runner = LightDockRunner(receptor, peptide, config, tmp_path)

        # run() requires setup.json to exist; its contents are not read here.
        (tmp_path / "setup.json").write_text("{}")

        captured: list = []

        def fake_exec(script, args, cwd, timeout, what):
            captured.append((script, args))

        monkeypatch.setattr(runner, "_exec", fake_exec)
        runner.run()

        assert captured, "run() did not invoke the engine"
        _script, args = captured[0]
        assert "--seed" in args
        assert args[args.index("--seed") + 1] == "123"
        # Positional contract preserved: setup file then step count.
        assert args[0] == "setup.json"
        assert args[1] == "5"


class TestPeptidePrepStage:
    """Tests for PeptidePrepStage in DAG."""

    def test_stage_validate_missing_pdb(self, sample_job_spec, tmp_path):
        """Validation fails if peptide PDB doesn't exist."""
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["peptide"]["source"] = "pdb"
        job_spec_dict["peptide"]["path"] = "/nonexistent/peptide.pdb"

        job = JobRequest(**job_spec_dict)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=__import__("datetime").datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "output",
            manifest=manifest,
            dry_run=True,
        )

        stage = PeptidePrepStage()
        with pytest.raises(ValueError, match="not found"):
            stage.validate(ctx)

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips actual execution."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_peptide.pdb"
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["peptide"]["source"] = "pdb"
        job_spec_dict["peptide"]["path"] = str(pdb_path)

        job = JobRequest(**job_spec_dict)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=__import__("datetime").datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "output",
            manifest=manifest,
            dry_run=True,  # Dry-run mode
        )

        stage = PeptidePrepStage()
        stage.validate(ctx)  # Should pass
        stage.run(ctx)  # Should do nothing
        stage.verify(ctx)  # Should pass (dry-run)

        # No prepared peptide should be created
        assert not (ctx.output_dir / "peptide_prepared.pdb").exists()


class TestLightDockStage:
    """Tests for LightDockStage in DAG."""

    def test_stage_validate_missing_prepared_pdb(self, sample_job_spec, tmp_path):
        """Validation fails if prepared PDBs don't exist."""
        pdb_path = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["receptor"]["source"] = "pdb"
        job_spec_dict["receptor"]["path"] = str(pdb_path)

        job = JobRequest(**job_spec_dict)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=__import__("datetime").datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=tmp_path / "output",
            manifest=manifest,
            dry_run=True,
        )

        stage = LightDockStage()
        # Should fail because prepared PDBs don't exist
        with pytest.raises(ValueError, match="not found"):
            stage.validate(ctx)

    def test_stage_dry_run_skip(self, sample_job_spec, tmp_path):
        """Dry-run mode skips actual docking execution."""
        receptor_pdb = Path(__file__).parent / "fixtures" / "test_receptor.pdb"
        peptide_pdb = Path(__file__).parent / "fixtures" / "test_peptide.pdb"

        # Create prepared PDBs
        output_dir = tmp_path / "output"
        output_dir.mkdir(parents=True)
        import shutil

        shutil.copy(receptor_pdb, output_dir / "receptor_prepared.pdb")
        shutil.copy(peptide_pdb, output_dir / "peptide_prepared.pdb")

        job_spec_dict = sample_job_spec.copy()
        job_spec_dict["receptor"]["source"] = "pdb"
        job_spec_dict["receptor"]["path"] = str(receptor_pdb)

        job = JobRequest(**job_spec_dict)
        manifest = ManifestRecord(
            job_id=job.job_id,
            created_at=__import__("datetime").datetime.utcnow(),
            input_hash="test",
            git_commit="test",
        )

        ctx = ExecutionContext(
            job_spec=job,
            working_dir=tmp_path / "work",
            output_dir=output_dir,
            manifest=manifest,
            dry_run=True,  # Dry-run mode
        )

        stage = LightDockStage()
        stage.validate(ctx)  # Should pass
        stage.run(ctx)  # Should do nothing (dry-run, LightDock not installed)
        stage.verify(ctx)  # Should pass (dry-run)
