#!/usr/bin/env python
"""Predict a 3D peptide structure from an amino-acid sequence with ESMFold.

Runs the HuggingFace ``facebook/esmfold_v1`` model locally (single sequence,
no MSA, no network calls at inference time) and writes a PDB whose chain ID and
residue numbering match the rest of the pipeline. This is a drop-in alternative
to ``build_peptide_from_sequence.py``: same CLI, same output contract, but it
produces a *folded* starting conformation instead of a forced-extended one.

Must run inside the dedicated ``.venv-fold`` environment (torch + transformers).
The model weights are downloaded once to the HuggingFace cache; set
``HF_HUB_OFFLINE=1`` to forbid any network access after the first download.
"""

import argparse
import json
import os
import sys
from pathlib import Path

# Reduce CUDA fragmentation; read by the caching allocator at first CUDA alloc,
# so it must be set before torch initialises CUDA (hence module top).
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

# The 20 standard amino acids in one-letter code. ESMFold only understands
# these; anything else (B/J/O/U/X/Z and the like) has no token to fold.
STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")

MAX_PEPTIDE_LENGTH = 100

# Chain-ID column (index 21) of a PDB coordinate record.
_PEP_CHAIN_COL = 21
_COORD_PREFIXES = ("ATOM", "HETATM")

DEFAULT_MODEL = "facebook/esmfold_v1"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence", required=True, help="One-letter amino-acid sequence")
    parser.add_argument("--output", required=True, help="Output PDB path")
    parser.add_argument("--chain", default="B", help="Chain id for the output")
    parser.add_argument("--json-out", help="Optional path to write a JSON summary of the fold")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="HuggingFace model id for ESMFold")
    parser.add_argument(
        "--device",
        default="auto",
        help="Torch device: 'auto' (CUDA if present else CPU), 'cuda', or 'cpu'",
    )
    return parser


def validate_sequence(raw: str) -> str:
    """Normalise and check a peptide sequence; exit with a FATAL message on error."""
    sequence = "".join(raw.split()).upper()
    if not sequence:
        raise SystemExit("FATAL: peptide sequence is empty")
    if len(sequence) > MAX_PEPTIDE_LENGTH:
        raise SystemExit(
            f"FATAL: peptide sequence is {len(sequence)} residues; the limit is "
            f"{MAX_PEPTIDE_LENGTH}. Longer chains are not peptides and should be "
            "supplied as a PDB structure."
        )
    invalid = sorted(set(sequence) - STANDARD_AA)
    if invalid:
        raise SystemExit(
            f"FATAL: sequence contains non-standard residue code(s): {''.join(invalid)}. "
            "Only the 20 standard amino acids (ACDEFGHIKLMNPQRSTVWY) can be folded."
        )
    return sequence


def _relabel_chain_text(pdb_text: str, chain_id: str) -> str:
    """Rewrite the chain-ID column of every coordinate record to ``chain_id``."""
    out = []
    for line in pdb_text.splitlines():
        if line.startswith(_COORD_PREFIXES) and len(line) > _PEP_CHAIN_COL:
            line = line[:_PEP_CHAIN_COL] + chain_id + line[_PEP_CHAIN_COL + 1 :]
        out.append(line)
    return "\n".join(out) + "\n"


# ESMFold's 3B language model needs ~6 GB in fp16 plus the folding trunk and
# activations; require this much free VRAM before choosing CUDA in auto mode.
_MIN_FREE_VRAM_BYTES = 8 * 1024**3


def _resolve_device(choice: str):
    import torch

    if choice == "cpu":
        return "cpu"
    if choice == "cuda":
        if not torch.cuda.is_available():
            raise SystemExit("FATAL: --device cuda requested but no CUDA device is available")
        return "cuda"
    # auto: use CUDA only when it exists and has enough free memory, else CPU.
    if not torch.cuda.is_available():
        return "cpu"
    try:
        free, _total = torch.cuda.mem_get_info()
    except Exception:
        return "cuda"
    return "cuda" if free >= _MIN_FREE_VRAM_BYTES else "cpu"


def fold(sequence: str, model_id: str, device_choice: str):
    """Run ESMFold and return (pdb_text, mean_plddt, min_plddt, device)."""
    try:
        import numpy as np
        import torch
        from transformers import AutoTokenizer, EsmForProteinFolding
    except ImportError as exc:  # pragma: no cover - environment guard
        raise SystemExit(
            "FATAL: ESMFold dependencies are not available in this environment. "
            "Expected torch + transformers in .venv-fold."
        ) from exc

    device = _resolve_device(device_choice)

    try:
        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = EsmForProteinFolding.from_pretrained(model_id, low_cpu_mem_usage=True)
    except Exception as exc:
        raise SystemExit(f"FATAL: could not load ESMFold model '{model_id}': {exc}") from exc

    model = model.eval()
    if device == "cuda":
        # Cast the 3B language model to fp16 *before* moving to the GPU: a 12 GB
        # card cannot hold the fp32 copy even transiently. The folding trunk is
        # small and stays fp32 for numerical stability.
        model.esm = model.esm.half()
        model = model.to(device)
        torch.backends.cuda.matmul.allow_tf32 = True
        try:
            model.trunk.set_chunk_size(64)
        except Exception:
            pass
    else:
        model = model.to(device)

    inputs = tokenizer([sequence], return_tensors="pt", add_special_tokens=False)["input_ids"].to(device)

    with torch.no_grad():
        outputs = model(inputs)

    # Prefer the model's own PDB serialiser when present; fall back to the
    # openfold helper used in the HuggingFace ESMFold reference.
    pdb_list = None
    if hasattr(model, "output_to_pdb"):
        try:
            pdb_list = model.output_to_pdb(outputs)
        except Exception:
            pdb_list = None
    if pdb_list is None:
        pdb_list = _outputs_to_pdb(outputs)

    pdb_text = pdb_list[0]

    # plddt: ESMFold reports per-atom confidence in 0..1 (atom37 layout). Average
    # over existing atoms per residue, then over residues, and scale to 0..100.
    plddt = outputs["plddt"]
    mask = outputs["atom37_atom_exists"]
    plddt_np = plddt[0].detach().to("cpu").float().numpy()
    mask_np = mask[0].detach().to("cpu").float().numpy()
    denom = mask_np.sum(axis=-1)
    per_res = (plddt_np * mask_np).sum(axis=-1) / np.clip(denom, 1.0, None)
    scale = 100.0 if float(per_res.max()) <= 1.0 else 1.0
    per_res = per_res * scale
    mean_plddt = float(np.mean(per_res))
    min_plddt = float(np.min(per_res))

    return pdb_text, mean_plddt, min_plddt, device


def _outputs_to_pdb(outputs):
    """Convert raw ESMFold outputs to PDB strings (HuggingFace reference recipe)."""
    from transformers.models.esm.openfold_utils.feats import atom14_to_atom37
    from transformers.models.esm.openfold_utils.protein import Protein as OFProtein
    from transformers.models.esm.openfold_utils.protein import to_pdb

    final_atom_positions = atom14_to_atom37(outputs["positions"][-1], outputs)
    outputs = {k: v.to("cpu").numpy() for k, v in outputs.items()}
    final_atom_positions = final_atom_positions.cpu().numpy()
    final_atom_mask = outputs["atom37_atom_exists"]
    pdbs = []
    for i in range(outputs["aatype"].shape[0]):
        aa = outputs["aatype"][i]
        pred_pos = final_atom_positions[i]
        mask = final_atom_mask[i]
        resid = outputs["residue_index"][i] + 1
        pred = OFProtein(
            aatype=aa,
            atom_positions=pred_pos,
            atom_mask=mask,
            residue_index=resid,
            b_factors=outputs["plddt"][i],
            chain_index=outputs["chain_index"][i] if "chain_index" in outputs else None,
        )
        pdbs.append(to_pdb(pred))
    return pdbs


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    sequence = validate_sequence(args.sequence)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    pdb_text, mean_plddt, min_plddt, device = fold(sequence, args.model, args.device)
    pdb_text = _relabel_chain_text(pdb_text, args.chain)
    output.write_text(pdb_text)

    atom_records = sum(1 for line in pdb_text.splitlines() if line.startswith(_COORD_PREFIXES))
    if atom_records == 0:
        raise SystemExit(f"FATAL: ESMFold produced no atoms for {output}; refusing to report success")

    summary = {
        "sequence": sequence,
        "num_residues": len(sequence),
        "atom_records": atom_records,
        "chain": args.chain,
        "output": str(output),
        "conformation": "esmfold_predicted",
        "builder": "ESMFold",
        "method": "esmfold",
        "model": args.model,
        "device": device,
        "mean_plddt": round(mean_plddt, 2),
        "min_plddt": round(min_plddt, 2),
    }
    if args.json_out:
        json_out = Path(args.json_out)
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(summary, indent=2))

    # A short status line on stdout, so a caller watching logs sees the confidence.
    print(f"ESMFold ok: {len(sequence)} res, mean pLDDT {mean_plddt:.1f}, device {device}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
