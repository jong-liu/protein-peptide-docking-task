"""
API Integration Tests — Frontend & Backend Connection

Tests complete workflows:
- User registration & authentication
- Job submission & status tracking
- Result retrieval
- Admin operations

Run with: pytest tests/test_api_integration.py -v
Or use: bash scripts/test-api.sh (manual HTTP tests)
"""

import json
import os
import tempfile
import uuid

import pytest

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Fixtures
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


TEST_ADMIN_PASSWORD = "admin"
TEST_DEMO_PASSWORD = "demo"

# A receptor these tests can legitimately submit. Receptor-from-sequence used
# to be used here, but the pipeline has no structure-prediction step, so those
# jobs were accepted and then failed during execution — the tests asserted a
# submission that could never produce a result. demo/ is an allowed input root.
DEMO_RECEPTOR = "demo/sample-receptor.pdb"


@pytest.fixture(scope="session")
def api_app():
    """Create Flask app for testing, isolated from the real deployment.

    The environment must be set *before* importing backend.api_server: that
    module reads its directories, JWT secret and seed credentials into
    module-level constants at import time, so overriding them afterwards had no
    effect — the tests silently ran against the real data dir and the real
    backend/.env credentials, which is why they could not log in.
    """
    temp_dir = tempfile.mkdtemp(prefix="docking-api-tests-")

    os.environ["JOBS_DIR"] = os.path.join(temp_dir, "jobs")
    os.environ["RESULTS_DIR"] = os.path.join(temp_dir, "results")
    os.environ["DATA_DIR"] = os.path.join(temp_dir, "data")
    os.environ["LOGS_DIR"] = os.path.join(temp_dir, "logs")
    # At least 32 chars: api_server refuses to start with a weak signing key.
    os.environ["JWT_SECRET"] = "test-only-jwt-secret-padded-to-32-chars"
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
    os.environ["DEMO_USERNAME"] = "demo"
    os.environ["DEMO_PASSWORD"] = TEST_DEMO_PASSWORD

    for key in ("JOBS_DIR", "RESULTS_DIR", "DATA_DIR", "LOGS_DIR"):
        os.makedirs(os.environ[key], exist_ok=True)

    from backend import api_server

    # Seeding normally happens in api_server's __main__ block, which does not
    # run on import, so the test users would not exist.
    api_server._init_users()

    api_server.app.config["TESTING"] = True
    return api_server.app


@pytest.fixture
def api_client(api_app):
    """Get Flask test client."""
    return api_app.test_client()


@pytest.fixture
def admin_token(api_client):
    """Get admin JWT token."""
    response = api_client.post(
        "/api/login",
        json={"username": "admin", "password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    return response.json["token"]


@pytest.fixture
def user_token(api_client, admin_token):
    """Create and get regular user token."""
    # Register user. The app's users.json is seeded once per session, so by the
    # second test that needs this fixture "testuser" already exists and register
    # answers 409 — treat that as success instead of failing on ordering.
    reg_response = api_client.post(
        "/api/register",
        json={
            "username": "testuser",
            "email": "test@example.com",
            "password": "password123",
        },
    )
    assert reg_response.status_code in (
        201,
        409,
    ), f"unexpected register status {reg_response.status_code}: {reg_response.data!r}"

    # Approve user (as admin)
    headers = {"Authorization": f"Bearer {admin_token}"}
    approve_response = api_client.post(
        "/api/admin/users/testuser/approve",
        headers=headers,
    )
    assert approve_response.status_code == 200

    # Login
    login_response = api_client.post(
        "/api/login",
        json={"username": "testuser", "password": "password123"},
    )
    assert login_response.status_code == 200
    return login_response.json["token"]


@pytest.fixture
def fresh_user_token(api_client, admin_token):
    """Token for a brand-new approved user, with no job history of its own."""
    username = f"user-{uuid.uuid4().hex[:8]}"
    password = "password123"

    reg = api_client.post(
        "/api/register",
        json={"username": username, "email": f"{username}@example.com", "password": password},
    )
    assert reg.status_code == 201, f"register failed: {reg.data!r}"

    approve = api_client.post(
        f"/api/admin/users/{username}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert approve.status_code == 200, f"approve failed: {approve.data!r}"

    login = api_client.post("/api/login", json={"username": username, "password": password})
    assert login.status_code == 200, f"login failed: {login.data!r}"
    return login.json["token"]


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Health & Public Endpoints
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestHealth:
    """Test health check endpoint."""

    def test_health_check(self, api_client):
        """Test API health check."""
        response = api_client.get("/api/health")
        assert response.status_code == 200
        data = response.json
        assert data["status"] == "ok"
        assert "version" in data


class TestStaticFrontend:
    """The frontend is served from the same origin as the API."""

    def test_root_serves_index_html(self, api_client):
        """GET / returns the frontend index page, not a 404."""
        response = api_client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.content_type
        assert b"<html" in response.data.lower()

    def test_static_asset_served(self, api_client):
        """A frontend asset like app.js is served at its root path."""
        response = api_client.get("/app.js")
        assert response.status_code == 200

    def test_api_not_shadowed_by_static(self, api_client):
        """The catch-all static route must not swallow /api/* endpoints."""
        response = api_client.get("/api/health")
        assert response.status_code == 200
        assert response.json["status"] == "ok"

    def test_unknown_api_path_404s(self, api_client):
        """An /api/ path with no route 404s rather than serving a file."""
        response = api_client.get("/api/does-not-exist")
        assert response.status_code == 404

    def test_path_traversal_blocked(self, api_client):
        """safe_join must reject attempts to escape the frontend directory."""
        response = api_client.get("/../backend/api_server.py")
        assert response.status_code == 404


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Authentication
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestAuthentication:
    """Test login and registration."""

    def test_admin_login(self, api_client):
        """Test admin login."""
        response = api_client.post(
            "/api/login",
            json={"username": "admin", "password": TEST_ADMIN_PASSWORD},
        )
        assert response.status_code == 200
        data = response.json
        assert "token" in data
        assert data["username"] == "admin"
        assert data["role"] == "admin"

    def test_login_invalid_credentials(self, api_client):
        """Test login with invalid credentials."""
        response = api_client.post(
            "/api/login",
            json={"username": "admin", "password": "wrong"},
        )
        assert response.status_code == 401
        assert "error" in response.json

    def test_register_user(self, api_client):
        """Test user registration."""
        response = api_client.post(
            "/api/register",
            json={
                "username": "newuser",
                "email": "new@example.com",
                "password": "securepass123",
            },
        )
        assert response.status_code == 201
        assert "message" in response.json

    def test_register_duplicate_username(self, api_client):
        """Test registration with duplicate username."""
        # First registration
        api_client.post(
            "/api/register",
            json={
                "username": "duplicate",
                "email": "dup1@example.com",
                "password": "password123",
            },
        )

        # Duplicate attempt
        response = api_client.post(
            "/api/register",
            json={
                "username": "duplicate",
                "email": "dup2@example.com",
                "password": "password123",
            },
        )
        assert response.status_code == 409
        assert "already exists" in response.json["error"]

    def test_register_weak_password(self, api_client):
        """Test registration with weak password."""
        response = api_client.post(
            "/api/register",
            json={
                "username": "weakpass",
                "email": "weak@example.com",
                "password": "short",
            },
        )
        assert response.status_code == 400
        assert "at least 8 characters" in response.json["error"]


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Job Submission & Management
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestJobSubmission:
    """Test job submission and management."""

    def test_submit_job_valid(self, api_client, user_token):
        """Test valid job submission."""
        headers = {"Authorization": f"Bearer {user_token}"}

        job_spec = {
            "receptor": {
                "source": "pdb",
                "path": DEMO_RECEPTOR,
                "chain": "A",
            },
            "peptide": {
                "source": "sequence",
                "sequence": "RPKLGYAA",
                "chain": "B",
            },
            "docking": {
                "swarms": 10,
                "glowworms": 5,
                "steps": 100,
            },
            "output": {
                "top_complexes": 9,
            },
        }

        response = api_client.post(
            "/api/jobs",
            json=job_spec,
            headers=headers,
        )
        assert response.status_code == 202
        data = response.json
        assert "job_id" in data
        assert data["status"] == "pending"

    def test_submit_job_missing_required_fields(self, api_client, user_token):
        """Test job submission with missing fields."""
        headers = {"Authorization": f"Bearer {user_token}"}

        response = api_client.post(
            "/api/jobs",
            json={
                "receptor": {
                    "source": "sequence",
                    "sequence": "MVHLTPEEKS",
                },
                # Missing peptide and docking
            },
            headers=headers,
        )
        assert response.status_code == 400
        assert "error" in response.json

    def test_submit_job_unauthenticated(self, api_client):
        """Test job submission without authentication."""
        response = api_client.post(
            "/api/jobs",
            json={"receptor": {}, "peptide": {}, "docking": {}},
        )
        assert response.status_code == 401


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Job History & Status
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestJobHistory:
    """Test job listing and status retrieval."""

    def test_list_jobs_empty(self, api_client, fresh_user_token):
        """A user who has submitted nothing sees an empty job list.

        This uses its own freshly created user: the shared "testuser" accumulates
        jobs from the submission tests, so asserting emptiness for that account
        only held when this test ran first.
        """
        headers = {"Authorization": f"Bearer {fresh_user_token}"}
        response = api_client.get("/api/jobs", headers=headers)
        assert response.status_code == 200
        data = response.json
        assert data["count"] == 0
        assert data["jobs"] == []

    def test_list_jobs_after_submission(self, api_client, user_token):
        """Test listing jobs after submission."""
        headers = {"Authorization": f"Bearer {user_token}"}

        # Submit job
        job_spec = {
            "receptor": {"source": "pdb", "path": DEMO_RECEPTOR},
            "peptide": {"source": "sequence", "sequence": "RPKLGYAA"},
            "docking": {"swarms": 10, "glowworms": 5, "steps": 100},
            "output": {"top_complexes": 9},
        }
        submit_response = api_client.post(
            "/api/jobs",
            json=job_spec,
            headers=headers,
        )
        job_id = submit_response.json["job_id"]

        # List jobs
        list_response = api_client.get("/api/jobs", headers=headers)
        assert list_response.status_code == 200
        data = list_response.json
        assert data["count"] >= 1

        # Find submitted job
        jobs = data["jobs"]
        job_ids = [j["job_id"] for j in jobs]
        assert job_id in job_ids

    def test_get_job_details(self, api_client, user_token):
        """Test retrieving job details."""
        headers = {"Authorization": f"Bearer {user_token}"}

        # Submit job
        job_spec = {
            "receptor": {"source": "pdb", "path": DEMO_RECEPTOR},
            "peptide": {"source": "sequence", "sequence": "RPKLGYAA"},
            "docking": {"swarms": 10, "glowworms": 5, "steps": 100},
            "output": {"top_complexes": 9},
        }
        submit_response = api_client.post(
            "/api/jobs",
            json=job_spec,
            headers=headers,
        )
        job_id = submit_response.json["job_id"]

        # Get details
        details_response = api_client.get(
            f"/api/jobs/{job_id}",
            headers=headers,
        )
        assert details_response.status_code == 200
        data = details_response.json
        assert data["job_id"] == job_id
        assert data["status"] == "pending"

    def test_get_nonexistent_job(self, api_client, user_token):
        """Test retrieving non-existent job."""
        headers = {"Authorization": f"Bearer {user_token}"}
        response = api_client.get(
            "/api/jobs/nonexistent-id",
            headers=headers,
        )
        assert response.status_code == 404


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Progress, Download & Delete
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestProgressDownloadDelete:
    """Live progress field, result download (.zip), and job deletion.

    Jobs are created and mutated directly through the app's jobs_manager rather
    than POSTed, so a background worker cannot race the assertions. All calls go
    through the admin token, whose role bypasses per-user ownership checks.
    """

    def _mgr(self):
        from backend import api_server

        return api_server.jobs_manager

    def test_progress_field_served(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        stages = ["input-validation", "receptor-prep", "lightdock"]
        self._mgr().update_job_progress(job_id, "receptor-prep", 1, len(stages), stages, completed=1)

        resp = api_client.get(f"/api/jobs/{job_id}", headers=headers)
        assert resp.status_code == 200
        progress = resp.json["progress"]
        assert progress["current_stage"] == "receptor-prep"
        assert progress["total"] == 3
        assert progress["completed"] == 1
        assert progress["stages"] == stages

    def test_download_rejects_incomplete_job(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        resp = api_client.get(f"/api/download/{job_id}", headers=headers)
        assert resp.status_code == 400

    def test_download_completed_job_returns_zip(self, api_client, admin_token):
        import io
        import zipfile
        from pathlib import Path

        from backend import api_server

        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})

        # Seed a result directory and mark the job completed.
        result_dir = Path(api_server.RESULTS_DIR) / job_id
        result_dir.mkdir(parents=True, exist_ok=True)
        (result_dir / "summary.json").write_text('{"ok": true}')
        (result_dir / "report").mkdir(exist_ok=True)
        (result_dir / "report" / "ranked_poses.csv").write_text("rank,score\n1,-10\n")
        self._mgr().update_job_status(job_id, "completed")

        resp = api_client.get(f"/api/download/{job_id}", headers=headers)
        assert resp.status_code == 200
        assert resp.mimetype == "application/zip"

        names = zipfile.ZipFile(io.BytesIO(resp.data)).namelist()
        assert "summary.json" in names
        assert "report/ranked_poses.csv" in names

    def test_delete_nonexistent_job(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        resp = api_client.delete("/api/jobs/does-not-exist", headers=headers)
        assert resp.status_code == 404

    def test_delete_running_job_blocked(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._mgr().update_job_status(job_id, "running")
        resp = api_client.delete(f"/api/jobs/{job_id}", headers=headers)
        assert resp.status_code == 409
        # Still present.
        assert api_client.get(f"/api/jobs/{job_id}", headers=headers).status_code == 200

    def test_delete_removes_job_and_results(self, api_client, admin_token):
        from pathlib import Path

        from backend import api_server

        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._mgr().update_job_status(job_id, "completed")
        result_dir = Path(api_server.RESULTS_DIR) / job_id
        result_dir.mkdir(parents=True, exist_ok=True)
        (result_dir / "summary.json").write_text("{}")

        resp = api_client.delete(f"/api/jobs/{job_id}", headers=headers)
        assert resp.status_code == 200
        assert resp.json["deleted"] is True
        # Gone from the API and from disk.
        assert api_client.get(f"/api/jobs/{job_id}", headers=headers).status_code == 404
        assert not result_dir.exists()

    def test_delete_requires_auth(self, api_client):
        resp = api_client.delete("/api/jobs/whatever")
        assert resp.status_code == 401


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: In-page 3D structure viewer endpoints
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestResultStructureViewer:
    """/api/results/<id>/poses and /structure/<rank> feed the Job History viewer."""

    def _mgr(self):
        from backend import api_server

        return api_server.jobs_manager

    def _seed_completed(self, job_id, *, ranks=(1, 2), score_type="lightdock_rigid_body"):
        """Lay down a report dir with ranked poses + their PDBs and mark done."""
        from pathlib import Path

        from backend import api_server

        result_dir = Path(api_server.RESULTS_DIR) / job_id
        report = result_dir / "report"
        poses = report / "poses"
        poses.mkdir(parents=True, exist_ok=True)

        rows = ["rank,pdb_path,score,score_type,cluster_id,file_size_kb"]
        for r in ranks:
            rows.append(f"{r},/abs/pose_{r}.pdb,{10.0 - r},{score_type},{r},12.3")
            (poses / f"top_{r:02d}.pdb").write_text(
                f"ATOM      1  CA  GLY A   1       0.000   0.000   {float(r):.3f}  1.00  0.00           C\n"
                "TER\nEND\n"
            )
        (report / "ranked_poses.csv").write_text("\n".join(rows) + "\n")
        summary = {"num_clusters": len(ranks), "score_type": score_type, "refinement_enabled": False}
        (report / "summary.json").write_text(json.dumps(summary))
        self._mgr().update_job_status(job_id, "completed")

    def _seed_complexes(self, job_id, *, ranks=(1, 2, 3, 4)):
        """Lay down a refinement-off lightdock_complexes export (top-N by score)."""
        from pathlib import Path

        from backend import api_server

        cdir = Path(api_server.RESULTS_DIR) / job_id / "lightdock_complexes"
        cdir.mkdir(parents=True, exist_ok=True)
        rows = ["rank,filename,source_pose,lightdock_score"]
        for r in ranks:
            rows.append(f"{r},complex_{r:02d}.pdb,pose_{r:03d}.pdb,{10.0 - r}")
            (cdir / f"complex_{r:02d}.pdb").write_text(
                "ATOM      1  CA  GLY A   1       0.000   0.000   0.000  1.00  0.00           C\nTER\nEND\n"
            )
        (cdir / "complexes.csv").write_text("\n".join(rows) + "\n")
        self._mgr().update_job_status(job_id, "completed")

    def test_poses_lists_ranked_entries(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1, 2, 3))

        resp = api_client.get(f"/api/results/{job_id}/poses", headers=headers)
        assert resp.status_code == 200
        body = resp.json
        assert body["score_type"] == "lightdock_rigid_body"
        assert body["num_clusters"] == 3
        poses = body["poses"]
        assert [p["rank"] for p in poses] == [1, 2, 3]
        assert all(p["available"] for p in poses)
        assert poses[0]["score"] == 9.0

    def test_poses_flag_missing_pdb_as_unavailable(self, api_client, admin_token):
        from pathlib import Path

        from backend import api_server

        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1, 2))
        # Remove one pose file: its row should still list but be unavailable.
        (Path(api_server.RESULTS_DIR) / job_id / "report" / "poses" / "top_02.pdb").unlink()

        resp = api_client.get(f"/api/results/{job_id}/poses", headers=headers)
        avail = {p["rank"]: p["available"] for p in resp.json["poses"]}
        assert avail == {1: True, 2: False}

    def test_structure_returns_pdb(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1,))

        resp = api_client.get(f"/api/results/{job_id}/structure/1", headers=headers)
        assert resp.status_code == 200
        assert resp.mimetype == "chemical/x-pdb"
        assert "ATOM" in resp.data.decode()

    def test_structure_missing_rank_404s(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1,))

        resp = api_client.get(f"/api/results/{job_id}/structure/9", headers=headers)
        assert resp.status_code == 404

    def test_poses_rejects_incomplete_job(self, api_client, admin_token):
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        resp = api_client.get(f"/api/results/{job_id}/poses", headers=headers)
        assert resp.status_code == 400

    def test_jobs_list_carries_top_scores(self, api_client, admin_token):
        # The Job History list shows Top 1–5 docking scores inline, so a
        # completed job's list entry must carry them without a poses fetch.
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_complexes(job_id, ranks=(1, 2, 3, 4, 5, 6))

        resp = api_client.get("/api/jobs", headers=headers)
        assert resp.status_code == 200
        entry = next(j for j in resp.json["jobs"] if j["job_id"] == job_id)
        assert entry["score_type"] == "lightdock_rigid_body"
        # Top 5 only, in rank order, each with its score.
        assert [s["rank"] for s in entry["top_scores"]] == [1, 2, 3, 4, 5]
        assert entry["top_scores"][0]["score"] == 9.0

    def test_jobs_list_omits_top_scores_when_none(self, api_client, admin_token):
        # A completed job with no ranked export must not grow a top_scores key.
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._mgr().update_job_status(job_id, "completed")

        resp = api_client.get("/api/jobs", headers=headers)
        entry = next(j for j in resp.json["jobs"] if j["job_id"] == job_id)
        assert "top_scores" not in entry

    def test_viewer_requires_auth(self, api_client):
        assert api_client.get("/api/results/x/poses").status_code == 401
        assert api_client.get("/api/results/x/structure/1").status_code == 401

    def test_complexes_export_preferred_over_clustered(self, api_client, admin_token):
        # A refinement-off job clusters into one representative but exports all
        # top-N complexes; the viewer must offer the richer top-N set.
        headers = {"Authorization": f"Bearer {admin_token}"}
        job_id = self._mgr().create_job("someone", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1,))  # clustered set: only 1
        self._seed_complexes(job_id, ranks=(1, 2, 3, 4))  # export: 4

        resp = api_client.get(f"/api/results/{job_id}/poses", headers=headers)
        body = resp.json
        assert body["source"] == "complexes"
        assert [p["rank"] for p in body["poses"]] == [1, 2, 3, 4]
        assert body["score_type"] == "lightdock_rigid_body"
        # Cluster count is meaningless for the pre-clustering export.
        assert body["num_clusters"] is None
        # Rank 3 loads from the export, not the single clustered pose.
        assert api_client.get(f"/api/results/{job_id}/structure/3", headers=headers).status_code == 200

    def test_structure_denies_other_user(self, api_client, user_token, fresh_user_token):
        # Owner (user_token) seeds a job; a different user must not read it.
        job_id = self._mgr().create_job("owner-uid-xyz", {"receptor": {}, "peptide": {}})
        self._seed_completed(job_id, ranks=(1,))
        resp = api_client.get(
            f"/api/results/{job_id}/structure/1",
            headers={"Authorization": f"Bearer {fresh_user_token}"},
        )
        assert resp.status_code == 403


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Access Control
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestAccessControl:
    """Test access control and permissions."""

    def test_admin_can_see_all_jobs(self, api_client, admin_token):
        """Test that admin can see all jobs."""
        # Register and login user
        api_client.post(
            "/api/register",
            json={
                "username": "admintest",
                "email": "admintest@example.com",
                "password": "password123",
            },
        )

        headers_admin = {"Authorization": f"Bearer {admin_token}"}
        api_client.post("/api/admin/users/admintest/approve", headers=headers_admin)

        user_token = api_client.post(
            "/api/login",
            json={"username": "admintest", "password": "password123"},
        ).json["token"]

        # User submits job
        job_spec = {
            "receptor": {"source": "pdb", "path": DEMO_RECEPTOR},
            "peptide": {"source": "sequence", "sequence": "RPKLGYAA"},
            "docking": {"swarms": 10, "glowworms": 5, "steps": 100},
            "output": {"top_complexes": 9},
        }
        api_client.post(
            "/api/jobs",
            json=job_spec,
            headers={"Authorization": f"Bearer {user_token}"},
        )

        # Admin lists all jobs
        response = api_client.get(
            "/api/jobs",
            headers=headers_admin,
        )
        assert response.status_code == 200
        assert response.json["count"] >= 1


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Admin Operations
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestAdminOperations:
    """Test admin-only operations."""

    def test_list_users(self, api_client, admin_token):
        """Test listing all users."""
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = api_client.get("/api/admin/users", headers=headers)
        assert response.status_code == 200
        data = response.json
        assert "users" in data
        assert "count" in data
        # Should at least have admin user
        assert len(data["users"]) >= 1

    def test_approve_user(self, api_client, admin_token):
        """Test user approval."""
        # Register user
        api_client.post(
            "/api/register",
            json={
                "username": "tobapprove",
                "email": "tobapprove@example.com",
                "password": "password123",
            },
        )

        # Approve as admin
        headers = {"Authorization": f"Bearer {admin_token}"}
        response = api_client.post(
            "/api/admin/users/tobapprove/approve",
            headers=headers,
        )
        assert response.status_code == 200

        # Try to login (should work now)
        login_response = api_client.post(
            "/api/login",
            json={"username": "tobapprove", "password": "password123"},
        )
        assert login_response.status_code == 200

    def test_non_admin_cannot_access_admin_endpoints(self, api_client, user_token):
        """Test that non-admin users cannot access admin endpoints."""
        headers = {"Authorization": f"Bearer {user_token}"}

        response = api_client.get(
            "/api/admin/users",
            headers=headers,
        )
        assert response.status_code == 403
        assert "error" in response.json


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
