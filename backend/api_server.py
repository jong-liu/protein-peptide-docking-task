"""
Protein-Peptide Docking Platform — REST API Server

Endpoints:
- POST /api/login              → Authenticate user
- POST /api/register           → Register new user (pending approval)
- POST /api/upload            → Upload a PDB structure, returns a usable path
- POST /api/fetch-pdb         → Fetch a receptor by RCSB PDB ID, returns a usable path
- POST /api/jobs              → Submit new docking job
- GET  /api/jobs              → List user's jobs
- GET  /api/jobs/<id>         → Get job status (incl. live stage progress)
- DELETE /api/jobs/<id>       → Delete a job and its results
- GET  /api/results/<id>      → Get job results
- GET  /api/results/<id>/poses → Ranked poses (metadata) for the 3D viewer
- GET  /api/results/<id>/structure/<rank> → One ranked complex PDB (viewer/download)
- GET  /api/download/<id>     → Download a completed job's results as a .zip
- GET  /api/admin/users       → List all users (admin only)
- POST /api/admin/users/<u>/approve → Approve user (admin only)
- GET  /api/health            → Health check

Usage:
    GH_TOKEN=... JWT_SECRET=... python backend/api_server.py

Frontend:
    GitHub Pages: https://jong-liu.github.io/protein-peptide-docking-task/
"""

import csv
import io
import json
import logging
import os
import re
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

# Support both invocation styles: run as a script (python backend/api_server.py),
# where this directory is on sys.path, and imported as a package member
# (from backend.api_server import app), as the tests do — where it is not.
try:
    from auth import AUTH_MANAGER_CONFIG_KEY, AuthManager, require_auth, require_admin
    from jobs_manager import JobsManager
    from pipeline_runner import PipelineRunner
    from uploads import (
        MAX_UPLOAD_BYTES,
        UploadError,
        allowed_input_roots,
        resolve_input_path,
        store_upload,
    )
except ModuleNotFoundError:  # pragma: no cover - import-path shim
    from backend.auth import (
        AUTH_MANAGER_CONFIG_KEY,
        AuthManager,
        require_auth,
        require_admin,
    )
    from backend.jobs_manager import JobsManager
    from backend.pipeline_runner import PipelineRunner
    from backend.uploads import (
        MAX_UPLOAD_BYTES,
        UploadError,
        allowed_input_roots,
        resolve_input_path,
        store_upload,
    )


# ── Load environment ──────────────────────────────────
# Load backend/.env explicitly: load_dotenv() with no argument searches the
# *current working directory*, so launching from the repo root (as systemd and
# run.sh both do) silently found no .env and fell back to the insecure defaults
# below — including JWT_SECRET="dev-secret-change-in-production".
load_dotenv(Path(__file__).resolve().parent / ".env")

PORT = int(os.environ.get("PORT", 5000))
HOST = os.environ.get("HOST", "127.0.0.1")
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret-change-in-production")
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")

# Refuse to run with a guessable signing key: anyone who knows it can mint
# admin tokens. Only bypassed explicitly for local development.
if not os.environ.get("ALLOW_INSECURE_JWT_SECRET"):
    if JWT_SECRET == "dev-secret-change-in-production" or len(JWT_SECRET) < 32:
        raise SystemExit(
            "FATAL: JWT_SECRET is missing, too short (<32 chars), or still the "
            "development default.\n"
            f"  Expected it in: {Path(__file__).resolve().parent / '.env'}\n"
            "  Generate one:   python3 -c \"import secrets; print(secrets.token_hex(32))\"\n"
            "  (set ALLOW_INSECURE_JWT_SECRET=1 to override for local dev only)"
        )

JOBS_DIR = os.environ.get("JOBS_DIR", "./jobs")
RESULTS_DIR = os.environ.get("RESULTS_DIR", "./results")
DATA_DIR = os.environ.get("DATA_DIR", "./backend/data")
LOGS_DIR = os.environ.get("LOGS_DIR", "./logs")

# Repository root; relative job-input paths (e.g. the bundled "demo/...") are
# resolved against it, not against the server's working directory.
REPO_ROOT = Path(__file__).resolve().parent.parent

# Static frontend served from the same origin as the API, so visiting
# https://ppdock.biobug.ai/ shows the UI and /api/* is the backend — one origin,
# no CORS between them. (GitHub Pages remains a valid second home for the same
# files; the frontend's API base is absolute, so it works from either origin.)
FRONTEND_DIR = REPO_ROOT / "frontend"

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")
DEMO_USERNAME = os.environ.get("DEMO_USERNAME", "demo")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "demo")

# Create directories
Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
Path(JOBS_DIR).mkdir(parents=True, exist_ok=True)
Path(RESULTS_DIR).mkdir(parents=True, exist_ok=True)
Path(LOGS_DIR).mkdir(parents=True, exist_ok=True)

# ── Logging ───────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Flask app ─────────────────────────────────────────
app = Flask(__name__)
CORS(app, origins=CORS_ORIGINS, allow_headers=["Authorization", "Content-Type"])

# Reject oversized uploads at the WSGI layer (HTTP 413) rather than buffering
# the whole body first.
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

# ── Managers ──────────────────────────────────────────
auth_manager = AuthManager(JWT_SECRET)
jobs_manager = JobsManager(JOBS_DIR, RESULTS_DIR)

# require_auth / require_admin read the manager from here.
app.config[AUTH_MANAGER_CONFIG_KEY] = auth_manager


def _on_job_update(job_id: str, status: str, error: str = None, result_url: str = None):
    """Callback when job status changes."""
    jobs_manager.update_job_status(job_id, status, result_url, error)
    logger.info(f"Job {job_id}: {status}" + (f" ({error})" if error else ""))


def _on_job_progress(job_id, current_stage, index, total, stages, completed):
    """Callback as each pipeline stage starts/finishes; persisted for polling."""
    jobs_manager.update_job_progress(
        job_id, current_stage, index, total, stages, completed
    )


pipeline_runner = PipelineRunner(
    JOBS_DIR,
    RESULTS_DIR,
    job_callback=_on_job_update,
    progress_callback=_on_job_progress,
)


# ── Users store ───────────────────────────────────────
USERS_FILE = os.path.join(DATA_DIR, "users.json")


def _init_users():
    """Initialize users.json with admin and demo users if not exists."""
    if not os.path.exists(USERS_FILE):
        users = {
            "admin": {
                "password": auth_manager.hash_password(ADMIN_PASSWORD),
                "email": "admin@localhost",
                "role": "admin",
                "approved": True,
            },
            "demo": {
                "password": auth_manager.hash_password(DEMO_PASSWORD),
                "email": "demo@localhost",
                "role": "user",
                "approved": True,
            }
        }
        with open(USERS_FILE, "w") as f:
            json.dump(users, f, indent=2)
        logger.info(f"Initialized users.json with {ADMIN_USERNAME} (admin) and {DEMO_USERNAME} (user)")


def _load_users() -> dict:
    """Load users from JSON."""
    if not os.path.exists(USERS_FILE):
        return {}
    with open(USERS_FILE, "r") as f:
        return json.load(f)


def _save_users(users: dict):
    """Save users to JSON."""
    with open(USERS_FILE, "w") as f:
        json.dump(users, f, indent=2)


# ── Routes ────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health_check():
    """Health check endpoint."""
    return jsonify({"status": "ok", "version": "1.0.0"}), 200


@app.route("/api/login", methods=["POST"])
def login():
    """Authenticate user and return JWT token."""
    try:
        data = request.get_json() or {}
        username = data.get("username", "").strip()
        password = data.get("password", "")

        if not username or not password:
            return jsonify({"error": "Missing username or password"}), 400

        users = _load_users()
        if username not in users:
            return jsonify({"error": "Invalid credentials"}), 401

        user_data = users[username]
        if not auth_manager.verify_password(user_data["password"], password):
            return jsonify({"error": "Invalid credentials"}), 401

        if not user_data.get("approved", False):
            return jsonify({"error": "User not approved by admin"}), 403

        # Generate token
        token = auth_manager.generate_token(username, username, user_data.get("role", "user"))
        logger.info(f"User {username} logged in")

        return jsonify(
            {
                "token": token,
                "username": username,
                "role": user_data.get("role", "user"),
            }
        ), 200

    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({"error": "Internal server error"}), 500


@app.route("/api/register", methods=["POST"])
def register():
    """Register new user (pending admin approval)."""
    try:
        data = request.get_json() or {}
        username = data.get("username", "").strip()
        email = data.get("email", "").strip()
        password = data.get("password", "")

        if not username or not password or not email:
            return jsonify({"error": "Missing required fields"}), 400

        if len(username) < 3 or len(username) > 20:
            return jsonify({"error": "Username must be 3-20 characters"}), 400

        if len(password) < 8:
            return jsonify({"error": "Password must be at least 8 characters"}), 400

        users = _load_users()
        if username in users:
            return jsonify({"error": "Username already exists"}), 409

        # Create user (not approved by default)
        users[username] = {
            "password": auth_manager.hash_password(password),
            "email": email,
            "role": "user",
            "approved": False,
        }
        _save_users(users)
        logger.info(f"New user registered: {username} (pending approval)")

        return jsonify({"message": "Registration submitted, awaiting admin approval"}), 201

    except Exception as e:
        logger.error(f"Registration error: {e}")
        return jsonify({"error": "Internal server error"}), 500


def _validate_structure_inputs(job_spec: dict) -> None:
    """
    Check the receptor/peptide inputs a submitted job names.

    Enforces three things the pipeline would otherwise discover far too late,
    or not at all:

    * a ``pdb`` source must point at a file inside a permitted directory
      (see uploads.resolve_input_path);
    * a ``sequence`` source must actually carry a sequence;
    * a receptor given as a sequence is rejected outright -- building a
      receptor fold from sequence needs a structure-prediction tool that this
      pipeline does not have, and the receptor preparation stage has no
      sequence path at all, so such a job could only fail or silently produce
      nothing.

    Raises:
        UploadError: With a message intended for the end user.
    """
    roots = allowed_input_roots(DATA_DIR, REPO_ROOT)

    for role in ("receptor", "peptide"):
        spec = job_spec.get(role)
        if not isinstance(spec, dict):
            raise UploadError(f"'{role}' must be an object")

        source = spec.get("source", "pdb" if role == "receptor" else "sequence")

        if source == "sequence":
            if role == "receptor":
                raise UploadError(
                    "Receptor from sequence is not supported: this pipeline has no "
                    "structure-prediction step, so there is nothing to fold a "
                    "receptor sequence into. Upload a receptor PDB instead."
                )
            if not str(spec.get("sequence", "")).strip():
                raise UploadError("Peptide sequence is empty")

        elif source == "pdb":
            resolved = resolve_input_path(
                spec.get("path", ""), roots, base_dir=REPO_ROOT
            )
            # Normalise to the verified absolute path so the pipeline opens
            # exactly what was checked, with no second resolution step.
            spec["path"] = str(resolved)

        else:
            raise UploadError(
                f"Unknown {role} source '{source}'; expected 'pdb' or 'sequence'"
            )


@app.route("/api/upload", methods=["POST"])
@require_auth
def upload_structure():
    """
    Accept a PDB structure upload and return a path usable in a job spec.

    The web client holds the user's structure locally, but the job contract
    names a server-side file, so this is the bridge between the two. Response:
    ``{"path": "...", "filename": "...", "size_bytes": N, "atom_records": N}``.
    """
    try:
        user = request.user

        uploaded = request.files.get("file")
        if uploaded is None:
            return jsonify(
                {"error": "No file part named 'file' in the request"}
            ), 400

        data = uploaded.read()
        stored = store_upload(DATA_DIR, user["user_id"], uploaded.filename, data)

        atom_records = sum(
            1
            for line in stored.read_text().splitlines()
            if line.startswith(("ATOM", "HETATM"))
        )
        logger.info(
            f"Upload stored for {user['username']}: {stored.name} "
            f"({len(data)} bytes, {atom_records} atom records)"
        )

        return jsonify(
            {
                "path": str(stored),
                "filename": stored.name,
                "size_bytes": len(data),
                "atom_records": atom_records,
            }
        ), 201

    except UploadError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return jsonify({"error": "Internal server error"}), 500


# RCSB assigns 4-character IDs (a digit followed by three alphanumerics in the
# classic scheme). We accept any 4-char alphanumeric and normalise to upper-case.
_PDB_ID_RE = re.compile(r"^[0-9A-Za-z]{4}$")
_RCSB_DOWNLOAD_URL = "https://files.rcsb.org/download/{pdb_id}.pdb"


def _detect_chains(pdb_text: str) -> list[str]:
    """Chain IDs present in a PDB (column 22 of ATOM/HETATM records)."""
    seen = []
    for line in pdb_text.splitlines():
        if line.startswith(("ATOM", "HETATM")) and len(line) > 21:
            c = line[21].strip()
            if c and c not in seen:
                seen.append(c)
    return seen


@app.route("/api/fetch-pdb", methods=["POST"])
@require_auth
def fetch_pdb():
    """
    Fetch a receptor structure from RCSB by PDB ID and store it as an upload.

    Lets the user give an identifier (e.g. ``1HPV``) instead of uploading a
    file. The raw coordinates are downloaded server-side and stored exactly like
    an upload; the pipeline's Preparation stage then normalises them (PDBFixer:
    strip heteroatoms/waters, add missing atoms) to produce the receptor
    structure used for docking. Response mirrors ``/api/upload`` plus a
    ``chains`` list so the client can resolve the receptor chain.
    """
    try:
        user = request.user
        body = request.get_json(silent=True) or {}
        raw_id = str(body.get("pdb_id", "")).strip()

        if not _PDB_ID_RE.match(raw_id):
            return jsonify(
                {"error": f"Invalid PDB ID '{raw_id}'; expected 4 alphanumeric characters (e.g. 1HPV)"}
            ), 400

        pdb_id = raw_id.upper()
        url = _RCSB_DOWNLOAD_URL.format(pdb_id=pdb_id)

        # Do not expose user identity to RCSB; a generic client name is enough.
        req = urllib.request.Request(url, headers={"User-Agent": "ppdock/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read(MAX_UPLOAD_BYTES + 1)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return jsonify(
                    {"error": f"PDB ID '{pdb_id}' was not found in RCSB"}
                ), 404
            logger.error(f"RCSB fetch failed for {pdb_id}: HTTP {e.code}")
            return jsonify({"error": f"RCSB returned HTTP {e.code} for '{pdb_id}'"}), 502
        except urllib.error.URLError as e:
            logger.error(f"RCSB fetch failed for {pdb_id}: {e.reason}")
            return jsonify({"error": "Could not reach RCSB to download the structure"}), 502

        # store_upload re-validates (coordinates present, size limit) and confines
        # the file to the per-user upload directory.
        stored = store_upload(DATA_DIR, user["user_id"], f"{pdb_id}.pdb", data)
        text = stored.read_text()
        atom_records = sum(
            1 for line in text.splitlines() if line.startswith(("ATOM", "HETATM"))
        )
        logger.info(
            f"Fetched {pdb_id} from RCSB for {user['username']}: "
            f"{stored.name} ({len(data)} bytes, {atom_records} atom records)"
        )

        return jsonify(
            {
                "path": str(stored),
                "filename": stored.name,
                "pdb_id": pdb_id,
                "size_bytes": len(data),
                "atom_records": atom_records,
                "chains": _detect_chains(text),
            }
        ), 201

    except UploadError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error(f"fetch-pdb error: {e}")
        return jsonify({"error": "Internal server error"}), 500


@app.route("/api/jobs", methods=["POST"])
@require_auth
def submit_job():
    """Submit new docking job."""
    try:
        user = request.user
        job_spec = request.get_json() or {}

        # Basic validation (full JobRequest schema is validated in the pipeline).
        # Only the fields JobRequest itself requires are checked here: "docking"
        # and the other stage configs carry default_factory values, so demanding
        # them rejected valid specs — including every file in demo/.
        required_keys = ["receptor", "peptide"]
        missing = [k for k in required_keys if k not in job_spec]
        if missing:
            return jsonify({"error": f"Missing required fields: {missing}"}), 400

        # Validate the structure inputs before the job is queued, so the user
        # gets the reason immediately instead of a job that fails minutes later
        # deep inside the pipeline.
        try:
            _validate_structure_inputs(job_spec)
        except UploadError as e:
            return jsonify({"error": str(e)}), 400

        # Create job
        job_id = jobs_manager.create_job(user["user_id"], job_spec)
        logger.info(f"Job {job_id} created by {user['username']}")

        # Start execution (async)
        pipeline_runner.run_job(job_id, background=True)

        return jsonify({"job_id": job_id, "status": "pending"}), 202

    except Exception as e:
        logger.error(f"Job submission error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/jobs", methods=["GET"])
@require_auth
def list_jobs():
    """List jobs (all if admin, only user's if regular user)."""
    try:
        user = request.user
        limit = int(request.args.get("limit", 50))

        # Admin sees all jobs, users see only their own
        user_id = None if user.get("role") == "admin" else user["user_id"]
        jobs = jobs_manager.list_jobs(user_id=user_id, limit=limit)

        # Attach the Top 1–5 docking scores to each completed job so the Job
        # History list can show them inline, without a per-job poses fetch.
        for job in jobs:
            if job.get("status") == "completed":
                top_scores, score_type = _top_scores_for_job(job.get("job_id"))
                if top_scores:
                    job["top_scores"] = top_scores
                    job["score_type"] = score_type

        return jsonify({"jobs": jobs, "count": len(jobs)}), 200

    except Exception as e:
        logger.error(f"List jobs error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/jobs/<job_id>", methods=["GET"])
@require_auth
def get_job(job_id):
    """Get job status."""
    try:
        user = request.user
        job = jobs_manager.get_job(job_id)

        if not job:
            return jsonify({"error": "Job not found"}), 404

        # Regular users can only see their own jobs
        if user.get("role") != "admin" and job.get("user_id") != user["user_id"]:
            return jsonify({"error": "Access denied"}), 403

        return jsonify(job), 200

    except Exception as e:
        logger.error(f"Get job error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/jobs/<job_id>", methods=["DELETE"])
@require_auth
def delete_job(job_id):
    """Delete a job and all of its artifacts."""
    try:
        user = request.user
        job = jobs_manager.get_job(job_id)

        if not job:
            return jsonify({"error": "Job not found"}), 404

        if user.get("role") != "admin" and job.get("user_id") != user["user_id"]:
            return jsonify({"error": "Access denied"}), 403

        # A running job is being worked on by a background worker; deleting its
        # files underneath it would race the writer. Make the user wait until it
        # settles (completed/failed) or stays pending.
        if job.get("status") == "running":
            return jsonify({"error": "Cannot delete a running job; wait for it to finish"}), 409

        jobs_manager.delete_job(job_id)
        logger.info(f"Job {job_id} deleted by {user['username']}")
        return jsonify({"job_id": job_id, "deleted": True}), 200

    except Exception as e:
        logger.error(f"Delete job error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/download/<job_id>", methods=["GET"])
@require_auth
def download_results(job_id):
    """Stream a completed job's result directory as a .zip attachment."""
    try:
        user = request.user
        job = jobs_manager.get_job(job_id)

        if not job:
            return jsonify({"error": "Job not found"}), 404

        if user.get("role") != "admin" and job.get("user_id") != user["user_id"]:
            return jsonify({"error": "Access denied"}), 403

        if job.get("status") != "completed":
            return jsonify({"error": "Job not completed"}), 400

        result_root = Path(RESULTS_DIR) / job_id
        if not result_root.is_dir():
            return jsonify({"error": "No results found for this job"}), 404

        # Zip in memory: result sets are small (top-N PDBs + CSV/JSON), so this
        # avoids writing a temp file and leaking it. Paths inside the archive are
        # relative to the job directory.
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(result_root.rglob("*")):
                if file_path.is_file():
                    zf.write(file_path, arcname=str(file_path.relative_to(result_root)))
        buffer.seek(0)

        return send_file(
            buffer,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"ppdock_{job_id}_results.zip",
        )

    except Exception as e:
        logger.error(f"Download error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/results/<job_id>", methods=["GET"])
@require_auth
def get_results(job_id):
    """Get job results."""
    try:
        user = request.user
        job = jobs_manager.get_job(job_id)

        if not job:
            return jsonify({"error": "Job not found"}), 404

        if user.get("role") != "admin" and job.get("user_id") != user["user_id"]:
            return jsonify({"error": "Access denied"}), 403

        if job.get("status") != "completed":
            return jsonify({"error": "Job not completed"}), 400

        # Get result manifest and file list
        manifest = jobs_manager.get_result_manifest(job_id)
        files = jobs_manager.list_result_files(job_id)

        return jsonify(
            {
                "job_id": job_id,
                "job_name": job.get("job_name") or job_id,
                "status": "completed",
                "manifest": manifest,
                "files": files,
                "download_url": f"/api/download/{job_id}",
            }
        ), 200

    except Exception as e:
        logger.error(f"Get results error: {e}")
        return jsonify({"error": str(e)}), 500


def _authorized_completed_job(job_id):
    """Shared guard for per-result reads.

    Returns ``(job, None)`` when the caller owns (or is admin over) a completed
    job, or ``(None, (response, status))`` describing why access is refused.
    """
    user = request.user
    job = jobs_manager.get_job(job_id)
    if not job:
        return None, (jsonify({"error": "Job not found"}), 404)
    if user.get("role") != "admin" and job.get("user_id") != user["user_id"]:
        return None, (jsonify({"error": "Access denied"}), 403)
    if job.get("status") != "completed":
        return None, (jsonify({"error": "Job not completed"}), 400)
    return job, None


def _safe_float(raw):
    raw = (raw or "").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _resolve_result_poses(job_id):
    """Ordered poses for a completed job, from the richer of two sources.

    Refinement-off jobs export *every* top-N LightDock complex, ranked by score
    with no clustering, under ``lightdock_complexes/`` — the fuller set to browse
    (clustering can collapse many good poses into one representative). When that
    export is present it wins; otherwise fall back to the clustered
    ``report/poses`` set (e.g. refinement-on or older jobs).

    Each entry maps a ``rank`` to a known file inside the results dir: the rank
    is derived from the pipeline's own CSV, and the PDB path is rebuilt from
    ``rank`` against a fixed subdirectory, so no caller-supplied name is ever
    joined onto the filesystem.
    """
    result_root = Path(RESULTS_DIR) / job_id

    complexes_csv = result_root / "lightdock_complexes" / "complexes.csv"
    if complexes_csv.is_file():
        poses = []
        with open(complexes_csv, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    rank = int(row.get("rank") or 0)
                except ValueError:
                    continue
                if rank <= 0:
                    continue
                poses.append(
                    {
                        "rank": rank,
                        "score": _safe_float(row.get("lightdock_score")),
                        "score_type": "lightdock_rigid_body",
                        "cluster_id": None,
                        "path": result_root / "lightdock_complexes" / f"complex_{rank:02d}.pdb",
                    }
                )
        return "complexes", poses

    ranked_csv = result_root / "report" / "ranked_poses.csv"
    poses = []
    if ranked_csv.is_file():
        with open(ranked_csv, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    rank = int(row.get("rank") or 0)
                except ValueError:
                    continue
                if rank <= 0:
                    continue
                cid_raw = (row.get("cluster_id") or "").strip()
                poses.append(
                    {
                        "rank": rank,
                        "score": _safe_float(row.get("score")),
                        # score_type is absent on jobs run before it was added;
                        # the viewer treats a blank type as "unknown direction".
                        "score_type": (row.get("score_type") or "").strip(),
                        "cluster_id": cid_raw or None,
                        "path": result_root / "report" / "poses" / f"top_{rank:02d}.pdb",
                    }
                )
    return "report", poses


def _top_scores_for_job(job_id, n=5):
    """Top-N (rank, score) pairs for a completed job, for the Job History list.

    Reuses the same ranked source as the 3D viewer so the inline scores match
    what View shows. Reads only small CSVs; returns ``([], "")`` when no ranked
    poses are available (e.g. an older job without the export).
    """
    try:
        _source, resolved = _resolve_result_poses(job_id)
    except Exception:  # noqa: BLE001 - a bad result dir must not break the list
        return [], ""
    top = sorted(resolved, key=lambda p: p["rank"])[:n]
    scores = [{"rank": p["rank"], "score": p["score"]} for p in top if p["score"] is not None]
    score_type = top[0]["score_type"] if top else ""
    return scores, score_type


@app.route("/api/results/<job_id>/poses", methods=["GET"])
@require_auth
def get_result_poses(job_id):
    """Return the ranked poses for the in-page 3D viewer.

    Each entry carries the rank, score (and its type/direction), cluster id and
    whether a loadable PDB exists. The structure bytes themselves are served by
    ``/api/results/<id>/structure/<rank>`` so the viewer fetches one at a time.
    """
    try:
        job, denied = _authorized_completed_job(job_id)
        if denied:
            return denied

        result_root = Path(RESULTS_DIR) / job_id
        source, resolved = _resolve_result_poses(job_id)
        poses = [
            {
                "rank": p["rank"],
                "score": p["score"],
                "score_type": p["score_type"],
                "cluster_id": p["cluster_id"],
                "available": p["path"].is_file(),
            }
            for p in resolved
        ]

        # summary.json explains the scale/direction and clustering of the run.
        summary = {}
        summary_path = result_root / "report" / "summary.json"
        if summary_path.is_file():
            try:
                with open(summary_path) as f:
                    summary = json.load(f)
            except (json.JSONDecodeError, OSError):
                summary = {}

        pose_score_type = resolved[0]["score_type"] if resolved else ""
        # Cluster count only applies to the clustered report set; the
        # lightdock_complexes export is top-N by raw score, pre-clustering.
        num_clusters = summary.get("num_clusters") if source == "report" else None

        return jsonify(
            {
                "job_id": job_id,
                "job_name": job.get("job_name") or job_id,
                "source": source,
                "poses": poses,
                "score_type": pose_score_type or summary.get("score_type") or "",
                "score_note": summary.get("score_note") or "",
                "num_clusters": num_clusters,
                "refinement_enabled": summary.get("refinement_enabled"),
            }
        ), 200

    except Exception as e:
        logger.error(f"Get result poses error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/results/<job_id>/structure/<int:rank>", methods=["GET"])
@require_auth
def get_result_structure(job_id, rank):
    """Serve one ranked complex PDB (chain A receptor + chain B peptide).

    ``rank`` is an integer path converter resolved against the same ordered pose
    set as ``/poses`` (see :func:`_resolve_result_poses`); the PDB path comes
    from that resolver, never from a caller-supplied name, so this read has no
    path-traversal surface.
    """
    try:
        _job, denied = _authorized_completed_job(job_id)
        if denied:
            return denied

        if rank < 1 or rank > 99:
            return jsonify({"error": "Invalid rank"}), 400

        _source, resolved = _resolve_result_poses(job_id)
        match = next((p for p in resolved if p["rank"] == rank), None)
        pose_path = match["path"] if match else None
        if not pose_path or not pose_path.is_file():
            return jsonify({"error": "Pose not found"}), 404

        return Response(
            pose_path.read_text(),
            mimetype="chemical/x-pdb",
            headers={"Content-Disposition": f'inline; filename="{job_id}_top_{rank:02d}.pdb"'},
        )

    except Exception as e:
        logger.error(f"Get result structure error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/users", methods=["GET"])
@require_auth
@require_admin
def admin_list_users():
    """List all users (admin only)."""
    try:
        users = _load_users()
        user_list = [
            {"username": u, "email": d.get("email"), "role": d.get("role"), "approved": d.get("approved")}
            for u, d in users.items()
        ]
        return jsonify({"users": user_list, "count": len(user_list)}), 200

    except Exception as e:
        logger.error(f"Admin list users error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/users/<username>/approve", methods=["POST"])
@require_auth
@require_admin
def admin_approve_user(username):
    """Approve pending user (admin only)."""
    try:
        users = _load_users()
        if username not in users:
            return jsonify({"error": "User not found"}), 404

        users[username]["approved"] = True
        _save_users(users)
        logger.info(f"User {username} approved by {request.user['username']}")

        return jsonify({"message": f"User {username} approved"}), 200

    except Exception as e:
        logger.error(f"Admin approve user error: {e}")
        return jsonify({"error": str(e)}), 500


# ── Static frontend ───────────────────────────────────
# Registered after every /api/* route. Werkzeug ranks fixed rules above the
# greedy <path:...> converter, so these never shadow the API; the guard below is
# belt-and-braces. send_from_directory uses safe_join, so "../" traversal 404s.

@app.route("/")
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:filename>")
def serve_frontend(filename):
    if filename.startswith("api/"):
        abort(404)
    return send_from_directory(FRONTEND_DIR, filename)


# ── Error handlers ────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Endpoint not found"}), 404


@app.errorhandler(500)
def internal_error(e):
    logger.error(f"Internal error: {e}")
    return jsonify({"error": "Internal server error"}), 500


# ── Main ──────────────────────────────────────────────

if __name__ == "__main__":
    _init_users()
    logger.info(f"Starting server on {HOST}:{PORT}")
    logger.info(f"CORS origins: {CORS_ORIGINS}")
    app.run(host=HOST, port=PORT, debug=False)
