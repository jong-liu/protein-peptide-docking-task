"""
API-level tests for the structure-upload endpoint and submit-time validation.

These exercise the path the browser actually takes: upload a structure, then
submit a job that references the returned path. Before the upload endpoint
existed, the frontend could only send a bare filename and every submitted job
failed at receptor preparation.
"""

import io

import pytest

# Reuse the app/client/token fixtures, which must configure the environment
# before backend.api_server is imported.
from tests.test_api_integration import (  # noqa: F401
    TEST_ADMIN_PASSWORD,
    TEST_DEMO_PASSWORD,
    admin_token,
    api_app,
    api_client,
    user_token,
)

VALID_PDB = (
    "ATOM      1  N   ALA A   1      -2.362   4.101  -0.366  1.00  0.00           N\n"
    "ATOM      2  CA  ALA A   1      -2.069   3.109  -1.429  1.00  0.00           C\n"
    "ATOM      3  C   ALA A   1      -0.578   2.897  -1.708  1.00  0.00           C\n"
    "END\n"
)


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _upload(api_client, token, content=VALID_PDB, filename="receptor.pdb"):
    return api_client.post(
        "/api/upload",
        headers=_auth(token),
        data={"file": (io.BytesIO(content.encode()), filename)},
        content_type="multipart/form-data",
    )


# -- upload endpoint -------------------------------------------------------


def test_upload_requires_authentication(api_client):
    response = _upload(api_client, token="not-a-real-token")
    assert response.status_code == 401


def test_upload_rejects_anonymous(api_client):
    response = api_client.post(
        "/api/upload",
        data={"file": (io.BytesIO(VALID_PDB.encode()), "r.pdb")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 401


def test_upload_stores_structure(api_client, user_token):
    response = _upload(api_client, user_token)
    assert response.status_code == 201, response.data

    body = response.json
    assert body["atom_records"] == 3
    assert body["filename"].endswith("_receptor.pdb")
    assert body["size_bytes"] == len(VALID_PDB.encode())
    assert body["path"]


def test_upload_rejects_missing_file_part(api_client, user_token):
    response = api_client.post(
        "/api/upload", headers=_auth(user_token), data={}, content_type="multipart/form-data"
    )
    assert response.status_code == 400
    assert "file" in response.json["error"]


def test_upload_rejects_file_without_coordinates(api_client, user_token):
    response = _upload(
        api_client, user_token, content="HEADER  nothing\nEND\n", filename="empty.pdb"
    )
    assert response.status_code == 400
    assert "ATOM" in response.json["error"]


def test_upload_rejects_empty_file(api_client, user_token):
    response = _upload(api_client, user_token, content="", filename="empty.pdb")
    assert response.status_code == 400


def test_upload_confines_traversing_filename(api_client, user_token):
    """A crafted filename must not place the file outside the upload area."""
    response = _upload(api_client, user_token, filename="../../../../tmp/escaped.pdb")
    assert response.status_code == 201
    assert "uploads" in response.json["path"]
    assert ".." not in response.json["path"]


# -- submitted job input validation ---------------------------------------


def _job_spec(receptor_path, peptide=None):
    return {
        "receptor": {"source": "pdb", "path": receptor_path, "chain": "A"},
        "peptide": peptide or {"source": "sequence", "sequence": "RPKL", "chain": "B"},
        "docking": {"swarms": 2, "glowworms": 3, "steps": 5},
    }


def test_submit_accepts_uploaded_path(api_client, user_token):
    """The end-to-end browser flow: upload, then submit referencing the path."""
    upload = _upload(api_client, user_token)
    assert upload.status_code == 201

    response = api_client.post(
        "/api/jobs", headers=_auth(user_token), json=_job_spec(upload.json["path"])
    )
    assert response.status_code == 202, response.data
    assert response.json["job_id"]


def test_submit_rejects_bare_filename(api_client, user_token):
    """
    What the frontend used to send.

    It never uploaded the file, only its name, so the server had nothing to
    open. That must be a clear 400 at submit, not a job that fails later.
    """
    response = api_client.post(
        "/api/jobs", headers=_auth(user_token), json=_job_spec("receptor.pdb")
    )
    assert response.status_code == 400
    assert "permitted directories" in response.json["error"]


def test_submit_rejects_absolute_path_outside_roots(api_client, user_token):
    response = api_client.post(
        "/api/jobs", headers=_auth(user_token), json=_job_spec("/etc/passwd")
    )
    assert response.status_code == 400
    assert "permitted directories" in response.json["error"]


def test_submit_rejects_receptor_from_sequence(api_client, user_token):
    """No structure-prediction step exists, so this cannot be honoured."""
    response = api_client.post(
        "/api/jobs",
        headers=_auth(user_token),
        json={
            "receptor": {"source": "sequence", "sequence": "MVHLTPEEK", "chain": "A"},
            "peptide": {"source": "sequence", "sequence": "RPKL", "chain": "B"},
        },
    )
    assert response.status_code == 400
    assert "Receptor from sequence is not supported" in response.json["error"]


def test_submit_rejects_empty_peptide_sequence(api_client, user_token):
    upload = _upload(api_client, user_token)
    response = api_client.post(
        "/api/jobs",
        headers=_auth(user_token),
        json=_job_spec(
            upload.json["path"], peptide={"source": "sequence", "sequence": "  "}
        ),
    )
    assert response.status_code == 400
    assert "empty" in response.json["error"].lower()


def test_submit_rejects_unknown_source(api_client, user_token):
    upload = _upload(api_client, user_token)
    response = api_client.post(
        "/api/jobs",
        headers=_auth(user_token),
        json=_job_spec(upload.json["path"], peptide={"source": "alphafold"}),
    )
    assert response.status_code == 400
    assert "Unknown peptide source" in response.json["error"]


def test_submit_rejects_non_object_receptor(api_client, user_token):
    response = api_client.post(
        "/api/jobs",
        headers=_auth(user_token),
        json={"receptor": "receptor.pdb", "peptide": {"source": "sequence", "sequence": "RPKL"}},
    )
    assert response.status_code == 400


def test_submit_normalises_path_to_absolute(api_client, user_token):
    """
    The queued spec must hold the verified absolute path.

    Otherwise the pipeline would resolve the path a second time, against its
    own working directory, and could open something other than what was
    checked.
    """
    upload = _upload(api_client, user_token)
    submit = api_client.post(
        "/api/jobs", headers=_auth(user_token), json=_job_spec(upload.json["path"])
    )
    assert submit.status_code == 202

    job = api_client.get(
        f"/api/jobs/{submit.json['job_id']}", headers=_auth(user_token)
    )
    assert job.status_code == 200
    assert job.json["spec"]["receptor"]["path"].startswith("/")
