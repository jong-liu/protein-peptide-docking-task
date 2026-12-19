# Protein-Peptide Docking Task

## Project goal

Build a reproducible, batch-capable protein-peptide docking pipeline that uses genuine docking algorithms rather than end-to-end complex prediction.

The pipeline follows this order:

`Input -> Preparation -> Constraints -> LightDock -> Filtering -> FlexPepDock -> QC/Scoring -> Clustering -> Top 9 Selection -> Report`

Use [PROJECT_PLAN.md](../PROJECT_PLAN.md) as the single source of truth for architecture, interfaces, risks, tests, and delivery phases.
Keep the original requirements in:

- [protein_peptide_docking_agent_technical_tasks.md](../protein_peptide_docking_agent_technical_tasks.md)
- [LightDock_FlexPepDock_Agent_Framework.md](../LightDock_FlexPepDock_Agent_Framework.md)
- [LightDock_FlexPepDock_Agent_prompt.md](../LightDock_FlexPepDock_Agent_prompt.md)

## Fixed structural conventions

- The receptor is chain A.
- The peptide is chain B.
- Accept a receptor PDB, peptide sequence or peptide PDB, and optional receptor binding-site residues.
- Use PDB plus structured JSON for structural I/O and execution metadata.
- Keep external commands behind dedicated adapters and outside core business logic.
- Define each agent with `validate(context)`, `run(context)`, `verify(context)`, `artifact_manifest`, and `failure_policy`.

## Implementation phases

- Phase 0: Python package, schemas, manifest, CLI, and dry-run DAG.
- Phase 1: Input validation, receptor/peptide preparation, and binding-site restraints.
- Phase 2: Genuine docking with LightDock, pose QC, and retry handling.
- Phase 3: FlexPepDock refinement, score parsing, and consensus scoring.
- Phase 4: RMSD clustering, deterministic Top 9 selection, and reporting.
- Phase 5: Containers, SLURM, benchmarks, and deployment documentation.

Implement the smallest complete, testable phase slice before expanding scope.

## Required tools and boundaries

- Use LightDock for restrained or global-local pose generation.
- Use Rosetta FlexPepDock for peptide refinement.
- Use reproducible Python, PDB/Biopython, PDBFixer, SciPy/scikit-learn, and adapter patterns already defined by the project.
- Do not use AlphaFold 3, Chai-1, Boltz-1, Boltz-2, or other end-to-end complex prediction systems as docking engines.
- Do not treat a single docking score as biological activity.
- Do not force-search restrictions without binding-site constraints.
- Do not claim a full LightDock or FlexPepDock success unless the executable is installed, authorized, and its outputs have been verified.
- Do not construct external shell commands from natural-language output or scatter tool invocation throughout business logic.

## Reproducibility and outputs

- Preserve immutable run manifests and stage artifacts.
- Record file paths, SHA-256 hashes, tool versions, parameters, and timestamps.
- Finished stages may be skipped only by hash cache; change in input, tool version, or parameters must invalidate the cache.
- Keep scoring and clustering deterministic.
- Use normalized consensus scoring rather than directly summing incompatible score scales.
- Output Top 9 PDB complexes and JSON/CSV summaries with complete, verifiable artifacts.

## Testing and validation

- Follow existing pytest patterns and add focused tests for behavior that is introduced or fixed.
- Run the smallest relevant test command first, then the broader suite when warranted.
- For new external-tool adapters, test executable checks, invalid inputs, timeouts, partial runs, and malformed or non-finite outputs.
- Surface errors explicitly; do not silently return success or fabricate missing outputs.
- Never place API keys, tokens, personal data, or secrets in the repository or generated logs.

## Working conventions

- Keep this project independent from the protein-ligand pipeline and do not overwrite or reuse that pipeline's tool-selection decisions.
- Use clear commit messages describing what changed and why.
- Update directly related documentation when behavior or interfaces change.
- Prefer precise, surgical changes that preserve existing behavior.
