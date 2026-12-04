"""
Protein–Peptide Docking Multi-Agent Pipeline

A fully automated, deterministic workflow for genuine protein-peptide docking:
- LightDock for restrained pose generation
- FlexPepDock for high-resolution refinement
- Consensus scoring and RMSD clustering
- Top 9 representative complex selection
"""

__version__ = "0.1.0"
__author__ = "Jong Liu"
__license__ = "MIT"

from peptide_docking.cli import main as cli_main

__all__ = ["cli_main", "__version__"]
