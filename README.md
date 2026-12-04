# Protein–Peptide Docking Task

Automated protein-peptide docking pipeline with multi-agent orchestration, using genuine docking algorithms (LightDock + FlexPepDock) instead of end-to-end structure prediction.

## Overview

- **Receptor preparation**: PDBFixer/Biopython normalization
- **LightDock docking**: Genuine, restrained pose generation
- **FlexPepDock refinement**: High-resolution peptide flexibility optimization
- **Consensus scoring**: Normalized multi-metric ranking
- **RMSD clustering**: Structural diversity selection
- **Top 9 output**: Deterministic representative complex selection

**Supported**: Linux, Docker, SLURM HPC, Apptainer/Singularity. See [PROJECT_PLAN.md](PROJECT_PLAN.md) for full technical design.

## Installation

### Prerequisites

- Python 3.11+
- pip / uv

### From source

```bash
git clone https://github.com/jong-liu/protein-peptide-docking-task.git
cd protein-peptide-docking-task
pip install -e .
```

### With development dependencies

```bash
pip install -e ".[dev]"
```

## Quick Start

### 1. Validate a job specification

```bash
peptide-dock validate --spec examples/job-sample.json
```

### 2. Preview the execution DAG

```bash
peptide-dock dry-run --spec examples/job-sample.json
```

### 3. Run the full pipeline (Phase 1+)

```bash
peptide-dock run --spec examples/job-sample.json --out results/example-001
```

## Job Specification

A job is defined by a JSON file with the following structure:

```json
{
  "job_id": "example-001",
  "receptor": {
    "chain": "A",
    "source": "pdb",
    "path": "receptor.pdb"
  },
  "peptide": {
    "chain": "B",
    "source": "sequence",
    "sequence": "RRWQWRMKKLG"
  },
  "binding_site_residues": ["A:152", "A:156", "A:160", "A:161"],
  "docking": {"swarms": 100, "glowworms": 200, "steps": 200},
  "output": {"top_complexes": 9}
}
```

See [examples/job-sample.json](examples/job-sample.json) for a complete example.

## Documentation

- [PROJECT_PLAN.md](PROJECT_PLAN.md) — Implementation roadmap & technical design
- [CLAUDE.md](CLAUDE.md) — Project blueprint & working mode
- [LightDock_FlexPepDock_Agent_Framework.md](LightDock_FlexPepDock_Agent_Framework.md) — System architecture
- [protein_peptide_docking_agent_technical_tasks.md](protein_peptide_docking_agent_technical_tasks.md) — Detailed requirements

## Testing

```bash
pytest tests/ -v
```

With coverage:

```bash
pytest tests/ --cov=peptide_docking --cov-report=html
```

## Development

Install dev dependencies:

```bash
pip install -e ".[dev]"
```

Lint & format:

```bash
ruff check src/ tests/
black --check src/ tests/
```

Auto-format:

```bash
ruff check --fix src/ tests/
black src/ tests/
```

Type checking:

```bash
mypy src/peptide_docking
```

## Deployment

- **Local**: Direct installation + CLI
- **Docker**: Build container with Dockerfile (Phase 5)
- **SLURM HPC**: SLURM adapter + job array management (Phase 5)
- **Apptainer**: Immutable container for HPC + external Rosetta mount (Phase 5)

## Citation

If you use this pipeline in research, please cite:

```
Liu, J. (2026). Protein-Peptide Docking Task. 
https://github.com/jong-liu/protein-peptide-docking-task
```

## License

MIT License — see LICENSE file for details.

## Author

Jong Liu — jong-liu@github.com

## Acknowledgments

- LightDock: https://github.com/lightdock/lightdock
- FlexPepDock (Rosetta): https://www.rosettacommons.org/
- Biopython: https://biopython.org/
- Pydantic: https://docs.pydantic.dev/
