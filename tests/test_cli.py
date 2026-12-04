"""
Unit tests for CLI module.
"""

import json
import tempfile
from pathlib import Path

import pytest

from peptide_docking.cli import cmd_dryrun, cmd_validate


class TestCLIValidate:
    """Tests for 'validate' subcommand."""

    def test_validate_valid_spec(self, tmp_job_spec, capsys):
        """Validate command returns 0 for valid spec."""
        class Args:
            spec = str(tmp_job_spec)
        
        result = cmd_validate(Args())
        assert result == 0
        captured = capsys.readouterr()
        assert "✓ Job spec valid" in captured.err or "✓ Job spec valid" in captured.out

    def test_validate_missing_file(self, capsys):
        """Validate command returns 1 for missing file."""
        class Args:
            spec = "/nonexistent/job.json"
        
        result = cmd_validate(Args())
        assert result == 1
        captured = capsys.readouterr()
        assert "not found" in captured.err or "not found" in captured.out

    def test_validate_invalid_json(self, capsys):
        """Validate command returns 1 for invalid JSON."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("{invalid json")
            f.flush()
            
            class Args:
                spec = f.name
            
            result = cmd_validate(Args())
            assert result == 1
            
            Path(f.name).unlink()

    def test_validate_missing_field(self, capsys):
        """Validate command returns 1 for missing required field."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"receptor": {}, "peptide": {}}, f)
            f.flush()
            
            class Args:
                spec = f.name
            
            result = cmd_validate(Args())
            assert result == 1
            
            Path(f.name).unlink()


class TestCLIDryRun:
    """Tests for 'dry-run' subcommand."""

    def test_dryrun_valid_spec(self, tmp_job_spec, capsys):
        """Dry-run command returns 0 and prints DAG preview."""
        class Args:
            spec = str(tmp_job_spec)
        
        result = cmd_dryrun(Args())
        assert result == 0
        captured = capsys.readouterr()
        output = captured.err + captured.out
        assert "DAG Preview" in output or "Stages" in output

    def test_dryrun_missing_file(self, capsys):
        """Dry-run command returns 1 for missing file."""
        class Args:
            spec = "/nonexistent/job.json"
        
        result = cmd_dryrun(Args())
        assert result == 1
