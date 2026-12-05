#!/bin/bash
#SBATCH --job-name=docking-peptide
#SBATCH --output=logs/docking-%j.log
#SBATCH --error=logs/docking-%j.err
#SBATCH --partition=gpu
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16GB
#SBATCH --time=4:00:00
#SBATCH --mail-type=ALL
#SBATCH --mail-user=user@example.com

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Protein-Peptide Docking Job Submission Script
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#
# Usage:
#   sbatch docking-job.sh job-spec.json
#
# Job spec format:
#   {
#     "receptor": {"source": "sequence", "sequence": "..."},
#     "peptide": {"source": "sequence", "sequence": "..."},
#     "docking": {"swarms": 10, "glowworms": 5, "steps": 100},
#     "output": {"top_complexes": 9}
#   }

set -e

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Configuration
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

JOB_SPEC="${1:?Job specification file required}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORK_DIR="${TMPDIR:-/tmp}/docking-${SLURM_JOB_ID}"
VENV="${PROJECT_DIR}/.venv"

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Log functions
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

log_info() {
  echo -e "${GREEN}[INFO]${NC} $*"
}

log_warn() {
  echo -e "${YELLOW}[WARN]${NC} $*"
}

log_error() {
  echo -e "${RED}[ERROR]${NC} $*"
}

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Main execution
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log "════════════════════════════════════════════════════════════════"
log "🧬 Protein-Peptide Docking Job"
log "════════════════════════════════════════════════════════════════"
log "Job ID: $SLURM_JOB_ID"
log "Node: $SLURM_NODELIST"
log "CPUs: $SLURM_CPUS_PER_TASK"
log "Memory: $SLURM_MEM_PER_NODE MB"
log "GPU: $SLURM_GPUS"
log "Time Limit: $SLURM_TIME_LIMIT s"
log "════════════════════════════════════════════════════════════════"

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 1: Validate job spec
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Validating job specification: $JOB_SPEC"

if [ ! -f "$JOB_SPEC" ]; then
  log_error "Job spec file not found: $JOB_SPEC"
  exit 1
fi

# Verify JSON validity
if ! python3 -m json.tool "$JOB_SPEC" > /dev/null; then
  log_error "Invalid JSON in job spec"
  exit 1
fi

log_info "✅ Job specification valid"

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 2: Setup working directory
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Setting up working directory: $WORK_DIR"
mkdir -p "$WORK_DIR"/{jobs,results,logs}
cp "$JOB_SPEC" "$WORK_DIR/jobs/job-spec.json"

cd "$WORK_DIR"
log_info "✅ Working directory ready"

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 3: Load Python environment
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Loading Python environment"

if [ ! -d "$VENV" ]; then
  log_warn "Virtual environment not found, creating..."
  cd "$PROJECT_DIR"
  python3 -m venv .venv
  .venv/bin/pip install -q -r backend/requirements.txt
fi

source "$VENV/bin/activate"
log_info "Python: $(python --version)"
log_info "✅ Environment activated"

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 4: Check external tools
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Checking required tools"

tools=("python3" "java")
for tool in "${tools[@]}"; do
  if command -v "$tool" &> /dev/null; then
    log_info "✅ $tool: $(command -v $tool)"
  else
    log_warn "⚠️  $tool not found (may be loaded via module)"
  fi
done

# Optional: Load HPC modules
if command -v module &> /dev/null; then
  log_info "Loading HPC modules..."
  module load python 2>/dev/null || true
  module load gcc 2>/dev/null || true
fi

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 5: Run docking pipeline
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Starting docking pipeline"

cd "$PROJECT_DIR"

# Run the CLI with job spec
export PYTHONPATH="${PROJECT_DIR}/src:${PYTHONPATH}"
export JOBS_DIR="$WORK_DIR/jobs"
export RESULTS_DIR="$WORK_DIR/results"

python -m peptide_docking.cli run \
  --spec "$WORK_DIR/jobs/job-spec.json" \
  --jobs-dir "$WORK_DIR/jobs" \
  --results-dir "$WORK_DIR/results" \
  2>&1 | tee "$WORK_DIR/logs/docking-run.log"

PIPELINE_EXIT_CODE=$?

if [ $PIPELINE_EXIT_CODE -eq 0 ]; then
  log_info "✅ Pipeline completed successfully"
else
  log_error "Pipeline failed with exit code $PIPELINE_EXIT_CODE"
  exit $PIPELINE_EXIT_CODE
fi

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 6: Archive results
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Archiving results"

RESULTS_TAR="${PROJECT_DIR}/results-${SLURM_JOB_ID}.tar.gz"
tar czf "$RESULTS_TAR" -C "$WORK_DIR" results/ logs/
log_info "Results saved to: $RESULTS_TAR"

# Optional: Copy to permanent storage
if [ -n "$RESULTS_ARCHIVE_DIR" ]; then
  mkdir -p "$RESULTS_ARCHIVE_DIR"
  cp "$RESULTS_TAR" "$RESULTS_ARCHIVE_DIR/"
  log_info "✅ Results archived to: $RESULTS_ARCHIVE_DIR"
fi

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Step 7: Cleanup
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log_info "Cleaning up temporary files"
rm -rf "$WORK_DIR"
log_info "✅ Cleanup complete"

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Job summary
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

log "════════════════════════════════════════════════════════════════"
log "✅ Job $SLURM_JOB_ID completed successfully"
log "Results: $RESULTS_TAR"
log "════════════════════════════════════════════════════════════════"
