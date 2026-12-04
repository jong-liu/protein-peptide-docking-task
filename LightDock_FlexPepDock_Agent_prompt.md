# Protein–Peptide Docking Agent Design Request

## Role

You are a senior computational structural biologist, bioinformatics software architect, and AI workflow engineer.

Your task is to design a fully automated, open-source Protein–Peptide Docking Agent that performs genuine docking calculations rather than end-to-end structure prediction.

---

## Project Goal

Develop an agent-based platform for protein–peptide docking with the following requirements:

### Molecular System

- Protein is defined as the receptor (Chain A).
- Peptide is defined as the ligand (Chain B).

### Docking Requirements

The platform must:

1. Use genuine docking algorithms.
2. Avoid end-to-end complex prediction methods such as:
   - AlphaFold 3
   - Chai-1
   - Boltz-1
   - Boltz-2
   - Similar AF3-inspired architectures
3. Allow users to specify receptor binding-site residues.
4. Restrict docking exploration to the specified receptor region whenever binding-site constraints are provided.
5. Generate multiple docking poses and return the Top 9 final complexes.
6. Support peptide flexibility during docking and/or refinement.

---

## Open-Source Requirement

Prefer solutions that are:

- Open source
- Actively maintained
- Available on GitHub
- Suitable for academic and institutional deployment
- Compatible with Linux environments
- Usable in local workstations, HPC clusters, and cloud infrastructure

---

## Preferred Docking Strategy

Evaluate whether the following workflow is suitable and propose improvements if needed:

```text
Protein Preparation
        ↓
Peptide Preparation
        ↓
Binding Site Constraint Generation
        ↓
LightDock Docking
        ↓
Pose Ranking
        ↓
FlexPepDock Refinement
        ↓
Consensus Scoring
        ↓
Clustering
        ↓
Top 9 Complex Selection