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
import sys
import pytest
import tempfile
from pathlib import Path

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Fixtures
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


@pytest.fixture(scope="session")
def api_app():
    """Create Flask app for testing."""
    import tempfile
    from backend.api_server import app
    
    # Use temporary databases
    temp_dir = tempfile.mkdtemp()
    
    # Override environment
    os.environ["JOBS_DIR"] = os.path.join(temp_dir, "jobs")
    os.environ["RESULTS_DIR"] = os.path.join(temp_dir, "results")
    os.environ["DATA_DIR"] = os.path.join(temp_dir, "data")
    os.environ["LOGS_DIR"] = os.path.join(temp_dir, "logs")
    os.environ["JWT_SECRET"] = "test-secret-key"
    
    for d in [os.environ.get("JOBS_DIR"), os.environ.get("RESULTS_DIR"), 
              os.environ.get("DATA_DIR"), os.environ.get("LOGS_DIR")]:
        os.makedirs(d, exist_ok=True)
    
    app.config["TESTING"] = True
    return app


@pytest.fixture
def api_client(api_app):
    """Get Flask test client."""
    return api_app.test_client()


@pytest.fixture
def admin_token(api_client):
    """Get admin JWT token."""
    response = api_client.post(
        "/api/login",
        json={"username": "admin", "password": "admin"},
    )
    assert response.status_code == 200
    return response.json["token"]


@pytest.fixture
def user_token(api_client, admin_token):
    """Create and get regular user token."""
    # Register user
    reg_response = api_client.post(
        "/api/register",
        json={
            "username": "testuser",
            "email": "test@example.com",
            "password": "password123",
        },
    )
    assert reg_response.status_code == 201
    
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


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tests: Authentication
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestAuthentication:
    """Test login and registration."""
    
    def test_admin_login(self, api_client):
        """Test admin login."""
        response = api_client.post(
            "/api/login",
            json={"username": "admin", "password": "admin"},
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
                "source": "sequence",
                "sequence": "MVHLTPEEKS",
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
    
    def test_list_jobs_empty(self, api_client, user_token):
        """Test listing jobs (empty)."""
        headers = {"Authorization": f"Bearer {user_token}"}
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
            "receptor": {"source": "sequence", "sequence": "MVHLTPEEKS"},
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
            "receptor": {"source": "sequence", "sequence": "MVHLTPEEKS"},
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
            "receptor": {"source": "sequence", "sequence": "MVHLTPEEKS"},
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
