#!/usr/bin/env python
"""
PyRosetta driver for FlexPepDock prepacking and refinement.

This script is **not** imported by the pipeline. It is executed as a
subprocess by ``peptide_docking.adapters.flexpeptide`` using the interpreter
of the dedicated PyRosetta virtual environment (``.venv-rosetta``). Keeping it
out-of-process is deliberate:

* PyRosetta pulls in ``numpy>=2`` while the LightDock engine environment is
  pinned to ``numpy<2``, so the two engines cannot share a virtualenv.
* ``pyrosetta.init()`` installs global process state (option system, RNG) that
  can be set only once per process. The documented FlexPepDock workflow is two
  separate runs -- prepack, then refine -- so each needs its own process.
* It keeps a multi-gigabyte scientific library out of the Flask API worker.

Modes
-----
``prepack``
    ``-flexpep_prepack``: optimise the side chains of each monomer separately,
    without docking. The Rosetta documentation strongly recommends this before
    refinement unless the side chains were already packed by Rosetta with the
    same score function.

``refine``
    ``-pep_refine``: high-resolution refinement of a coarse complex, which is
    what LightDock hands us.

Results are written as JSON to ``--json-out`` rather than stdout, because
Rosetta's tracer writes to stdout/stderr and would corrupt a piped payload.
"""

import argparse
import json
import sys
from pathlib import Path

# Rosetta reports some interface metrics it did not actually compute as an
# uninitialised unsigned integer (2**64). I_hb and I_unsat come back this way
# unless the corresponding pose-metric calculators are registered, so any
# value at that magnitude is dropped instead of being reported as a number.
UNSET_SENTINEL_THRESHOLD = 1e18


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Input complex PDB")
    parser.add_argument("--out-dir", required=True, help="Directory for output structures")
    parser.add_argument("--json-out", required=True, help="Where to write the result JSON")
    parser.add_argument(
        "--mode", choices=("prepack", "refine"), default="refine", help="Protocol mode"
    )
    parser.add_argument(
        "--nstruct",
        type=int,
        default=1,
        help="Decoys to generate (refine mode only); the best by total_score wins",
    )
    parser.add_argument("--receptor-chain", default="A", help="Receptor chain id")
    parser.add_argument("--peptide-chain", default="B", help="Peptide chain id")
    parser.add_argument(
        "--lowres-preoptimize",
        action="store_true",
        help="Centroid-mode pre-optimisation; advised when the start model is coarse",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=1111111,
        help="Rosetta RNG seed; fixed by default so runs are reproducible",
    )
    parser.add_argument("--prefix", default="pose", help="Output filename prefix")
    return parser


def rosetta_flags(args) -> str:
    """Assemble the pyrosetta.init() option string for this mode."""
    flags = [
        # Extra rotamers: "highly recommended" by the FlexPepDock docs.
        "-ex1",
        "-ex2aro",
        # Keep the input side-chain conformations as rotamer candidates.
        "-use_input_sc",
        # Deterministic runs: the pipeline promises reproducible artifacts.
        "-constant_seed",
        f"-jran {args.seed}",
        # Rosetta's tracer is extremely verbose and we capture structured
        # results ourselves.
        "-mute all",
        # LightDock output carries no side-chain-complete termini info and no
        # occupancy/B-factor conventions Rosetta cares about; tolerate it.
        "-ignore_unrecognized_res",
        "-ignore_zero_occupancy false",
    ]
    if args.mode == "prepack":
        flags.append("-flexpep_prepack")
    else:
        flags.append("-pep_refine")
        if args.lowres_preoptimize:
            flags.append("-lowres_preoptimize")
    return " ".join(flags)


def make_flags(pyrosetta, pose, receptor_chain: str, peptide_chain: str):
    """Build a FlexPepDockingFlags describing the two binding partners."""
    fpd = pyrosetta.rosetta.protocols.flexpep_docking
    flags = fpd.FlexPepDockingFlags()
    receptor_chains = pyrosetta.rosetta.utility.vector1_std_string()
    receptor_chains.append(receptor_chain)
    flags.set_receptor_chains(receptor_chains)
    flags.set_peptide_chain(peptide_chain)
    flags.updateChains(pose)
    return flags


def interface_metrics(pyrosetta, pose, flags, scorefxn) -> dict:
    """
    Compute FlexPepDock interface metrics, dropping uncomputed ones.

    Returns a dict of the metrics Rosetta actually produced -- normally
    ``I_sc`` (interface score), ``I_bsa`` (buried surface area) and
    ``I_pack``. ``I_hb``/``I_unsat`` require extra pose-metric calculators and
    are omitted rather than reported as their sentinel value.
    """
    fpd = pyrosetta.rosetta.protocols.flexpep_docking
    metrics_calc = fpd.FlexPepDockingPoseMetrics(flags)
    raw = metrics_calc.calc_interface_metrics(pose, 1, scorefxn)
    cleaned = {}
    for key in raw.keys():
        value = raw[key]
        if abs(value) >= UNSET_SENTINEL_THRESHOLD:
            continue
        cleaned[key] = float(value)
    return cleaned


def describe_chains(pose) -> list:
    info = pose.pdb_info()
    return [
        {
            "index": i,
            "pdb_chain": info.chain(pose.chain_begin(i)),
            "first_res": pose.chain_begin(i),
            "last_res": pose.chain_end(i),
        }
        for i in range(1, pose.num_chains() + 1)
    ]


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    input_pdb = Path(args.input)
    out_dir = Path(args.out_dir)
    json_out = Path(args.json_out)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_out.parent.mkdir(parents=True, exist_ok=True)

    if not input_pdb.is_file():
        raise SystemExit(f"FATAL: input complex not found: {input_pdb}")

    import pyrosetta  # noqa: E402 -- deferred: init flags must precede any use
    from pyrosetta.rosetta.protocols.flexpep_docking import FlexPepDockingProtocol

    pyrosetta.init(rosetta_flags(args), silent=True)

    start_pose = pyrosetta.pose_from_pdb(str(input_pdb))
    if start_pose.num_chains() < 2:
        raise SystemExit(
            f"FATAL: {input_pdb} has {start_pose.num_chains()} chain(s). FlexPepDock "
            "identifies the binding partners by chain and needs the receptor and the "
            "peptide in separate chains."
        )

    scorefxn = pyrosetta.get_fa_scorefxn()
    flags = make_flags(pyrosetta, start_pose, args.receptor_chain, args.peptide_chain)

    decoys = []
    nstruct = 1 if args.mode == "prepack" else max(1, args.nstruct)

    for index in range(1, nstruct + 1):
        pose = start_pose.clone()
        protocol = FlexPepDockingProtocol()
        protocol.apply(pose)

        status = str(protocol.get_last_move_status())
        total_score = float(scorefxn(pose))

        if args.mode == "prepack":
            out_pdb = out_dir / f"{args.prefix}_prepacked.pdb"
        else:
            out_pdb = out_dir / f"{args.prefix}_decoy_{index:03d}.pdb"
        pose.dump_pdb(str(out_pdb))

        decoy = {
            "decoy_index": index,
            "pdb": str(out_pdb),
            "total_score": total_score,
            "move_status": status,
        }
        if args.mode == "refine":
            decoy.update(interface_metrics(pyrosetta, pose, flags, scorefxn))
        decoys.append(decoy)

    # Rosetta energies are "lower is better", so the best decoy is the minimum
    # total_score. The FlexPepDock docs rank refinement models by the model
    # score column, which is this value.
    best = min(decoys, key=lambda d: d["total_score"])

    result = {
        "mode": args.mode,
        "input": str(input_pdb),
        "nstruct": nstruct,
        "seed": args.seed,
        "chains": describe_chains(start_pose),
        "receptor_chain": args.receptor_chain,
        "peptide_chain": args.peptide_chain,
        "lowres_preoptimize": bool(args.lowres_preoptimize),
        "decoys": decoys,
        "best": best,
        "pyrosetta_version": getattr(pyrosetta, "__version__", "unknown"),
    }
    json_out.write_text(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
