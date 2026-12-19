# Docking Engine Setup

## Peptide sequence preparation

A sequence-derived peptide is turned into a starting 3D structure by one of two
local methods, chosen per job via `peptide.structure_method`:

- **`esmfold`** / **`auto`** (default) — predict a *folded* conformation with
  local [ESMFold](https://github.com/facebookresearch/esm) (`facebook/esmfold_v1`,
  single sequence, no MSA). `auto` falls back to the extended builder if ESMFold
  is unavailable. A folded start usually fits the binding site better than a
  forced-extended chain, which is then refined by LightDock ANM + FlexPepDock.
- **`extended`** — a forced extended backbone from
  [PeptideBuilder](https://github.com/clauswilke/PeptideBuilder) 1.1.0, a direct
  project dependency needing no separate environment.

Nothing is sent off the host in either case. ESMFold downloads its weights once
to the HuggingFace cache; after that, inference is fully local.

```bash
# Extended backbone (PeptideBuilder, in the main .venv):
uv run python scripts/build_peptide_from_sequence.py \
  --sequence RRWQWRMKKLG --output peptide_init_00.pdb --chain B \
  --json-out peptide_init_00.json

# ESMFold prediction (in .venv-fold, see below):
.venv-fold/bin/python scripts/fold_peptide_esmfold.py \
  --sequence RRWQWRMKKLG --output peptide_init_00.pdb --chain B \
  --json-out peptide_init_00.json
```

### ESMFold — `.venv-fold`

ESMFold needs PyTorch + Transformers, which conflict with the LightDock and
pipeline environments, so it runs out-of-process in its own venv, like the
other engines. Not checked into git; a fresh clone must build it before
`esmfold`/`auto` sequence jobs can fold.

```bash
uv venv --python 3.11 .venv-fold
VIRTUAL_ENV=$PWD/.venv-fold uv pip install torch transformers accelerate scipy einops
# First fold downloads ~2.8 GB of weights to ~/.cache/huggingface.
```

Verified: `torch 2.16.0+cu132`, `transformers 5.27.1`, CUDA on an RTX 3060 (12 GB).

Memory notes (`scripts/fold_peptide_esmfold.py` handles these automatically):

- The `facebook/esmfold_v1` language model is 3B parameters — **12 GB in fp32**,
  too large to even load onto a 12 GB card. The script casts the LM to fp16 on
  the CPU *before* moving it to the GPU (~6 GB) and keeps the small folding
  trunk in fp32.
- `--device auto` (default) uses CUDA only when ≥ 8 GB VRAM is free, otherwise
  CPU. The GPU on this host is shared with a desktop session, so a tight-VRAM
  moment degrades to CPU rather than crashing the job.
- Set `HF_HUB_OFFLINE=1` to forbid any network access after the first download.

The two scientific engines this pipeline drives — **LightDock** (rigid-body
docking) and **Rosetta FlexPepDock** (peptide refinement) — each live in their
own virtual environment, and neither is checked into git. A fresh clone can
run the API and the test suite but **cannot dock anything** until these are
built.

Both stages degrade gracefully when their engine is absent: the pipeline
records a warning in the manifest and skips the stage rather than inventing
results. So a missing engine looks like a successful run with nothing in it —
check the manifest warnings if a job completes suspiciously fast.

## Why two separate environments

They cannot share one, for three independent reasons:

| | LightDock | PyRosetta |
|---|---|---|
| Python | **3.11 only** (0.9.4 calls `ConfigParser.readfp`, removed in 3.12) | 3.9–3.14 |
| NumPy | **`<2`** (C extensions target the pre-2.0 API) | **`>=2`** |
| Interface | command-line scripts | Python library with one-shot global init |

The NumPy pin alone makes a shared environment impossible. The API itself runs
on a third environment (`.venv`, Python 3.14) and invokes both engines as
subprocesses, so none of these constraints leak into the web service.

## LightDock — `.venv-engine`

```bash
uv venv --python 3.11 .venv-engine
uv pip install --python .venv-engine/bin/python setuptools wheel "numpy<2"
CFLAGS="-Wno-incompatible-pointer-types -Wno-error=incompatible-pointer-types" \
  uv pip install --python .venv-engine/bin/python --no-build-isolation lightdock==0.9.4
```

Verified versions: `lightdock 0.9.4`, `numpy 1.26.4`, `prody 2.6.1`,
`scipy 1.17.1`, `biopython 1.88`.

Three failure modes worth knowing, because none of the error messages point at
the real cause:

1. **`Python.h: No such file or directory`** while building prody — the Python
   version is too new for a prebuilt wheel. Use 3.11.
2. **`cdfire2.c: error: incompatible pointer types`** — modern GCC (this
   machine has 15.2.0) promotes that warning to an error. The `CFLAGS` above
   demote it. This looks like a NumPy 2 incompatibility but is not; pinning
   NumPy alone does not fix it.
3. **`'ConfigParser' object has no attribute 'readfp'`** at *runtime*, after a
   clean install — Python 3.12+. Rebuild on 3.11.

`--no-build-isolation` is required so the build sees the pinned NumPy instead
of fetching a fresh one.

## Rosetta FlexPepDock — `.venv-rosetta`

```bash
uv venv --python 3.12 .venv-rosetta
.venv-rosetta/bin/python -m ensurepip --upgrade
.venv-rosetta/bin/python -m pip install pyrosetta \
  --find-links https://west.rosettacommons.org/pyrosetta/quarterly/release.cxx11thread.serialization
```

Verified versions: `pyrosetta 2026.29+releasequarterly`, `numpy 2.5.5`.
About 3.2 GB installed; the download is ~1.5 GB.

### Licence

PyRosetta is **free for academic, non-profit and government use**. Commercial
use — *including fee-for-service work by academic users* — requires a paid
licence from University of Washington CoMotion (`license@uw.edu`). Installing
it is an acceptance of those terms, so this is a decision for the project
owner, not an implementation detail.

The *quarterly* release index is used rather than the weekly builds, because
weekly builds are deleted after a while and cannot support reproducible
results.

## Verifying

```bash
# LightDock
.venv-engine/bin/lightdock3_setup.py --help

# PyRosetta
.venv-rosetta/bin/python -c "
from pyrosetta.rosetta.protocols.flexpep_docking import FlexPepDockingProtocol; print('ok')"

# Both, as the pipeline discovers them
.venv/bin/python -c "
from peptide_docking.adapters.lightdock import find_lightdock_bin
from peptide_docking.adapters.flexpeptide import find_rosetta_python
print('lightdock:', find_lightdock_bin())
print('pyrosetta:', find_rosetta_python())"
```

Then the engine-backed tests:

```bash
.venv/bin/python -m pytest tests/test_flexpepdock_adapter.py -k real -q
```

These skip automatically when PyRosetta is absent, so a green suite does
**not** by itself prove the engine is installed.

## Overriding locations

Both adapters search in this order, so an engine installed elsewhere (a shared
cluster module, a container path) needs no code change:

| Engine | Environment variable | Then |
|---|---|---|
| LightDock | `LIGHTDOCK_PATH` (directory or script path) | `.venv-engine/bin`, then `$PATH` |
| PyRosetta | `PYROSETTA_PYTHON` (path to the interpreter) | `.venv-rosetta/bin/python`, then the current interpreter |

## What refinement actually does

Per pose, the adapter runs the two documented FlexPepDock steps as separate
processes (`scripts/flexpepdock_refine.py`):

1. **Prepack** (`-flexpep_prepack`) — optimise each monomer's side chains.
2. **Refine** (`-pep_refine -ex1 -ex2aro -use_input_sc -lowres_preoptimize`) —
   high-resolution refinement of the coarse LightDock complex.

Decoys are ranked by Rosetta `total_score` (lower is better) and the best is
published as `flexpeptide/pose_NNN_refined.pdb`, with `I_sc` (interface score)
and `I_bsa` recorded in `flexpeptide/refinement_scores.json`.

**Decoy counts matter.** Rosetta recommends **at least 200 decoys per pose**
for refinement, at roughly 3 CPU-minutes each. `RefinementConfig.decoys_per_pose`
defaults to `1`, which exercises the protocol but is not a production-quality
refinement. Any run below 200 adds an explicit under-sampling warning to the
manifest — that warning is not boilerplate, and results carrying it should not
be used for scientific conclusions.

## Known gap

Refined scores are written to `flexpeptide/refinement_scores.json` and the
manifest, but **`report/ranked_poses.csv` still reports `score=0.0`**. The
scoring/clustering chain does not carry engine scores through to the final
report. This predates refinement and affects LightDock scores the same way.
