"""
Protein-Peptide Docking Platform — REST API Server

Endpoints:
- POST /api/login              → Authenticate user
- POST /api/register           → Register new user (pending approval)
- POST /api/jobs              → Submit new docking job
- GET  /api/jobs              → List user's jobs
- GET  /api/jobs/<id>         → Get job status
- GET  /api/results/<id>      → Get job results
- GET  /api/admin/users       → List all users (admin only)
- POST /api/admin/users/<u>/approve → Approve user (admin only)
- GET  /api/health            → Health check

Usage:
    GH_TOKEN=... JWT_SECRET=... python backend/api_server.py

Frontend:
    GitHub Pages: https://jong-liu.github.io/protein-peptide-docking-task/
"""

import json
import logging
import os
from pathlib import Path

from flask import Flask, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv

from auth import AuthManager, require_auth, require_admin
from jobs_manager import JobsManager
from pipeline_runner import PipelineRunner


# ── Load environment ──────────────────────────────────
load_dotenv()

PORT = int(os.environ.get("PORT", 5000))
HOST = os.environ.get("HOST", "127.0.0.1")
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret-change-in-production")
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")

JOBS_DIR = os.environ.get("JOBS_DIR", "./jobs")
RESULTS_DIR = os.environ.get("RESULTS_DIR", "./results")
DATA_DIR = os.environ.get("DATA_DIR", "./backend/data")
LOGS_DIR = os.environ.get("LOGS_DIR", "./logs")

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

# ── Managers ──────────────────────────────────────────
auth_manager = AuthManager(JWT_SECRET)
jobs_manager = JobsManager(JOBS_DIR, RESULTS_DIR)


def _on_job_update(job_id: str, status: str, error: str = None, result_url: str = None):
    """Callback when job status changes."""
    jobs_manager.update_job_status(job_id, status, result_url, error)
    logger.info(f"Job {job_id}: {status}" + (f" ({error})" if error else ""))


pipeline_runner = PipelineRunner(JOBS_DIR, RESULTS_DIR, job_callback=_on_job_update)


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


@app.route("/api/jobs", methods=["POST"])
@require_auth
def submit_job(auth_manager=auth_manager):
    """Submit new docking job."""
    try:
        user = request.user
        job_spec = request.get_json() or {}

        # Basic validation (JobRequest schema is validated in pipeline)
        required_keys = ["receptor", "peptide", "docking"]
        if not all(k in job_spec for k in required_keys):
            return jsonify({"error": f"Missing required fields: {required_keys}"}), 400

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
def list_jobs(auth_manager=auth_manager):
    """List jobs (all if admin, only user's if regular user)."""
    try:
        user = request.user
        limit = int(request.args.get("limit", 50))

        # Admin sees all jobs, users see only their own
        user_id = None if user.get("role") == "admin" else user["user_id"]
        jobs = jobs_manager.list_jobs(user_id=user_id, limit=limit)

        return jsonify({"jobs": jobs, "count": len(jobs)}), 200

    except Exception as e:
        logger.error(f"List jobs error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/jobs/<job_id>", methods=["GET"])
@require_auth
def get_job(job_id, auth_manager=auth_manager):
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


@app.route("/api/results/<job_id>", methods=["GET"])
@require_auth
def get_results(job_id, auth_manager=auth_manager):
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
                "status": "completed",
                "manifest": manifest,
                "files": files,
                "download_url": f"/api/download/{job_id}",
            }
        ), 200

    except Exception as e:
        logger.error(f"Get results error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/users", methods=["GET"])
@require_auth
@require_admin
def admin_list_users(auth_manager=auth_manager):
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
def admin_approve_user(username, auth_manager=auth_manager):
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
