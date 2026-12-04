# LightDock + FlexPepDock Protein–Peptide Docking Agent Framework

## Objective

Develop a fully automated protein–peptide docking agent that:

- Accepts a protein receptor (Chain A)
- Accepts a peptide sequence or structure (Chain B)
- Supports user-defined receptor binding-site residues
- Uses true docking instead of end-to-end complex prediction
- Generates multiple docking poses
- Refines docking poses using Rosetta FlexPepDock
- Clusters results
- Outputs Top 9 representative complexes

---

# Why LightDock + FlexPepDock?

## LightDock

LightDock supports:

- Protein–protein docking
- Protein–peptide docking
- Residue restraints
- Binding-site guided docking
- Large-scale pose generation

The receptor binding residues can be explicitly supplied so that the search is focused around the desired interface.

## FlexPepDock

FlexPepDock is designed for:

- High-resolution peptide refinement
- Flexible peptide backbone optimization
- Side-chain repacking
- Interface refinement

Combining both tools creates a two-stage workflow:

1. Global/local docking search (LightDock)
2. High-resolution refinement (FlexPepDock)

---

# Agent Architecture

```text
Protein PDB (Chain A)
          │
          ▼
Binding Site Specification
          │
          ▼
Protein Preparation
          │
          ▼
Peptide Preparation
          │
          ▼
LightDock Docking
          │
          ▼
Top 100–500 Poses
          │
          ▼
Pose Filtering
          │
          ▼
FlexPepDock Refinement
          │
          ▼
Re-scoring
          │
          ▼
RMSD Clustering
          │
          ▼
Top 9 Representative Complexes
```

---

# Input Schema

```json
{
  "protein_pdb": "protein.pdb",
  "peptide_sequence": "RRWQWRMKKLG",
  "binding_site_residues": [
    "A:152",
    "A:156",
    "A:160",
    "A:161"
  ],
  "num_output_complexes": 9
}
```

---

# Stage 1: Protein Preparation

## Tasks

- Remove water molecules
- Fix missing atoms
- Assign protonation states
- Standardize residue names

## Recommended Tools

```text
PDBFixer
Reduce
Biopython
```

Output:

```text
protein_clean.pdb
```

---

# Stage 2: Peptide Preparation

## Option A

User provides PDB.

## Option B

Generate initial peptide structure.

Recommended:

```text
ESMFold
Chai-1
PEP-FOLD
```

Output:

```text
peptide_init.pdb
```

---

# Stage 3: Binding-Site Constraint Generation

User specifies receptor residues.

Example:

```text
152
156
160
161
```

Generate LightDock restraint file.

Example:

```text
A.K152
A.Y156
A.F160
A.R161
```

Output:

```text
restraints.list
```

---

# Stage 4: LightDock Docking

## Setup

```bash
lightdock3_setup.py \
protein_clean.pdb \
peptide_init.pdb \
100 \
-f restraints.list
```

## Run

```bash
lightdock3.py setup.json 200
```

Recommended:

```text
100 swarms
200 docking steps
```

Output:

```text
100–500 docking poses
```

---

# Stage 5: Ranking and Filtering

Rank by:

```text
LightDock score
Interface contacts
Restraint satisfaction
```

Retain:

```text
Top 50 poses
```

Output:

```text
selected_pose_001.pdb
...
selected_pose_050.pdb
```

---

# Stage 6: FlexPepDock Refinement

For each selected pose:

```bash
FlexPepDocking.linuxgccrelease \
-s pose_001.pdb \
-pep_refine true
```

Outputs:

```text
refined_001.pdb
score.sc
```

Repeat for all retained poses.

---

# Stage 7: Consensus Re-scoring

Combine:

```text
LightDock score
Rosetta total_score
Rosetta interface_score
Contact count
Buried surface area
```

Example:

```text
Final Score =
0.5 × RosettaScore
+0.3 × InterfaceScore
+0.2 × LightDockScore
```

Rank all refined complexes.

---

# Stage 8: RMSD Clustering

Cluster refined poses.

Recommended:

```text
MDTraj
scikit-learn
MMTSB
```

Typical cutoff:

```text
2–3 Å peptide RMSD
```

Output:

```text
Cluster 1
Cluster 2
...
Cluster N
```

---

# Stage 9: Final Top 9 Selection

For each cluster:

- Select cluster centroid
- Select best-scoring member

Return:

```text
Complex_01.pdb
Complex_02.pdb
Complex_03.pdb
Complex_04.pdb
Complex_05.pdb
Complex_06.pdb
Complex_07.pdb
Complex_08.pdb
Complex_09.pdb
```

---

# Suggested Agent Folder Layout

```text
project/
├── inputs/
├── receptor/
├── peptide/
├── restraints/
├── lightdock/
├── flexpepdock/
├── scoring/
├── clustering/
├── outputs/
│   ├── Complex_01.pdb
│   ├── Complex_02.pdb
│   └── Complex_09.pdb
└── reports/
```

---

# LangGraph Agent Design

```text
InputAgent
    ↓
ProteinPrepAgent
    ↓
PeptidePrepAgent
    ↓
ConstraintAgent
    ↓
LightDockAgent
    ↓
RankingAgent
    ↓
FlexPepDockAgent
    ↓
ScoringAgent
    ↓
ClusterAgent
    ↓
Top9SelectionAgent
    ↓
ReportAgent
```

---

# Final Deliverables

The agent should automatically generate:

- Top 9 complex PDB files
- Ranking table
- Docking score table
- Residue contact map
- Cluster summary report
- JSON metadata file
- Reproducible workflow log

This architecture is suitable for local deployment, HPC environments, cloud execution, and integration into a future protein–peptide docking platform.
