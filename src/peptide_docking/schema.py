"""
Data schema and contracts for protein-peptide docking pipeline.

Defines:
- JobRequest: Input job specification
- ReceptorSpec & PeptideSpec: Molecular input contracts
- BindingSiteConstraints: Restraint specification
- ManifestRecord: Stage execution artifact tracking
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(str, Enum):
    """Input source for molecular structure."""

    SEQUENCE = "sequence"
    PDB = "pdb"


class PeptideStructureMethod(str, Enum):
    """How to turn a peptide *sequence* into a starting 3D structure.

    Only applies when the peptide source is a sequence; a PDB upload already
    carries coordinates. All methods run locally — nothing is sent off the host.
    """

    # Predict a folded structure with local ESMFold; if that fails, fall back
    # to the extended-backbone builder. This is the default.
    AUTO = "auto"
    # Predict with ESMFold only; fail loudly if ESMFold is unavailable.
    ESMFOLD = "esmfold"
    # Forced extended-backbone conformer (PeptideBuilder); no folding.
    EXTENDED = "extended"


class ReceptorSpec(BaseModel):
    """Receptor (protein) input specification."""

    model_config = ConfigDict(use_enum_values=False)

    chain: str = Field(default="A", description="Chain ID in complex")
    source: SourceType = Field(default=SourceType.PDB, description="Input source type")
    path: Optional[str] = Field(default=None, description="Path to PDB file (if source=pdb)")
    sequence: Optional[str] = Field(default=None, description="FASTA sequence (if source=sequence)")

    @model_validator(mode="after")
    def validate_source_fields(self):
        """Cross-field validation: ensure required fields for source type."""
        if self.source == SourceType.PDB and not self.path:
            raise ValueError("path required when source=pdb")
        if self.source == SourceType.SEQUENCE and not self.sequence:
            raise ValueError("sequence required when source=sequence")
        return self


class PeptideSpec(BaseModel):
    """Peptide (ligand) input specification."""

    model_config = ConfigDict(use_enum_values=False)

    chain: str = Field(default="B", description="Chain ID in complex")
    source: SourceType = Field(default=SourceType.SEQUENCE, description="Input source type")
    path: Optional[str] = Field(default=None, description="Path to PDB file (if source=pdb)")
    sequence: Optional[str] = Field(default=None, description="FASTA sequence (if source=sequence)")
    conformer_count: int = Field(
        default=1,
        ge=1,
        le=1,
        description="Number of sequence-derived peptide conformers (currently one)",
    )
    structure_method: PeptideStructureMethod = Field(
        default=PeptideStructureMethod.AUTO,
        description="How to model a sequence-derived peptide structure (ignored for PDB uploads)",
    )

    @model_validator(mode="after")
    def validate_source_fields(self):
        """Cross-field validation: ensure required fields for source type."""
        if self.source == SourceType.PDB and not self.path:
            raise ValueError("path required when source=pdb")
        if self.source == SourceType.SEQUENCE and not self.sequence:
            raise ValueError("sequence required when source=sequence")
        return self


class DockingConfig(BaseModel):
    """LightDock configuration parameters."""

    swarms: int = Field(default=100, ge=1, description="Number of swarms")
    glowworms: int = Field(default=200, ge=1, description="Glowworms per swarm")
    steps: int = Field(default=200, ge=1, description="Simulation steps")
    max_workers: int = Field(default=4, ge=1, description="Max parallel workers")

    # Peptides are flexible: their bound backbone differs from any free-state
    # starting conformer, so rigid-body docking rarely reaches it. LightDock
    # models backbone flexibility with an Anisotropic Network Model (ANM, the
    # -anm flag), sampling collective normal modes during the global search.
    # This is the mechanism its own DNA/RNA flexibility tutorials use, and it is
    # the single most important setting for a *peptide* run -- hence default on.
    use_anm: bool = Field(
        default=True,
        description=(
            "Enable LightDock ANM backbone flexibility (-anm). On by default for "
            "peptide docking; set False for a faster rigid-body search. Costs "
            "roughly (1 + anm_lig + anm_rec) times the rigid-body sampling."
        ),
    )
    anm_lig: int = Field(
        default=10,
        ge=1,
        description=(
            "Number of non-trivial ANM modes for the peptide ligand (-al). "
            "Automatically clamped down to the 3N-6 modes a short peptide can "
            "support, so this is an upper bound, not a guarantee."
        ),
    )
    anm_rec: int = Field(default=10, ge=1, description="Number of ANM modes for the receptor (-ar)")
    seed: int = Field(
        default=324324,
        description=(
            "Random seed shared by LightDock's starting-point placement "
            "(--seed_points), ANM extent (--seed_anm) and the GSO search "
            "(--seed). Fixed so a given input yields a deterministic Top-N; "
            "LightDock's own defaults happen to match this value today, but the "
            "pipeline passes it explicitly rather than relying on that."
        ),
    )


class FilteringConfig(BaseModel):
    """Pose filtering after LightDock."""

    retain_poses: int = Field(default=50, ge=1, le=500, description="Top poses to retain for refinement")


class RefinementConfig(BaseModel):
    """FlexPepDock refinement configuration."""

    enabled: bool = Field(
        default=True,
        description=(
            "Run the Rosetta FlexPepDock refinement stage. When False the "
            "pipeline stops after LightDock + pose filtering and clusters/ranks "
            "the rigid-body poses directly -- much faster, at the cost of the "
            "flexible-backbone refinement. Defaults True for backward compatibility."
        ),
    )
    decoys_per_pose: int = Field(default=1, ge=1, description="Refinement decoys per input pose")
    max_workers: int = Field(default=4, ge=1, description="Max parallel Rosetta jobs")


class ClusteringConfig(BaseModel):
    """RMSD clustering configuration."""

    peptide_rmsd_cutoff_angstrom: float = Field(
        default=2.5, gt=0, description="Peptide RMSD threshold for clustering (Å)"
    )
    diversity_floor_angstrom: float = Field(
        default=1.5, gt=0, description="Min RMSD between selected complex pairs (Å)"
    )


class OutputConfig(BaseModel):
    """Output specification."""

    top_complexes: int = Field(default=9, ge=1, le=99, description="Number of output complexes")


class JobRequest(BaseModel):
    """
    Complete job specification for protein-peptide docking.

    Corresponds to PROJECT_PLAN.md § 5 (Input & Configuration Schema).
    """

    model_config = ConfigDict(
        use_enum_values=False,
        json_schema_extra={
            "example": {
                "job_id": "example-001",
                "receptor": {"chain": "A", "source": "pdb", "path": "protein.pdb"},
                "peptide": {"chain": "B", "source": "sequence", "sequence": "RRWQWRMKKLG"},
                "binding_site_residues": ["A:152", "A:156", "A:160", "A:161"],
                "docking": {"swarms": 100, "glowworms": 200, "steps": 200, "use_anm": True, "anm_lig": 10},
                "filtering": {"retain_poses": 50},
                "refinement": {"enabled": True, "decoys_per_pose": 1},
                "clustering": {"peptide_rmsd_cutoff_angstrom": 2.5},
                "output": {"top_complexes": 9},
            }
        },
    )

    job_id: str = Field(description="Unique job identifier")
    job_name: Optional[str] = Field(
        default=None,
        description="Human-friendly job label; falls back to the receptor ID when blank",
    )
    receptor: ReceptorSpec = Field(description="Receptor (protein) specification")
    peptide: PeptideSpec = Field(description="Peptide (ligand) specification")

    binding_site_residues: Optional[list[str]] = Field(
        default=None,
        description='Receptor binding-site residues as ["A:152", "A:156", ...] or None for unrestricted',
    )

    docking: DockingConfig = Field(default_factory=DockingConfig, description="LightDock parameters")
    filtering: FilteringConfig = Field(default_factory=FilteringConfig, description="Pose filtering params")
    refinement: RefinementConfig = Field(default_factory=RefinementConfig, description="FlexPepDock params")
    clustering: ClusteringConfig = Field(default_factory=ClusteringConfig, description="Clustering params")
    output: OutputConfig = Field(default_factory=OutputConfig, description="Output params")


@dataclass
class ArtifactRecord:
    """Record of a generated artifact (file + metadata)."""

    path: str
    stage: str
    sha256: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    description: str = ""


@dataclass
class ManifestRecord:
    """Execution manifest for a docking run."""

    job_id: str
    created_at: datetime
    input_hash: str
    git_commit: str
    container_digest: Optional[str] = None
    tool_versions: dict = field(default_factory=dict)
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    stage_status: dict = field(default_factory=dict)  # {stage_name: (status, timing)}
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
