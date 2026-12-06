"""
Tests for structure uploads and job-input path confinement.

The path-confinement tests matter beyond tidiness: ``receptor.path`` is
attacker-controlled JSON that the pipeline opens server-side, so a gap here
lets an authenticated user have arbitrary server files parsed.
"""

import os
from pathlib import Path

import pytest

from backend.uploads import (
    MAX_UPLOAD_BYTES,
    UploadError,
    allowed_input_roots,
    resolve_input_path,
    safe_upload_name,
    store_upload,
    upload_root,
    validate_pdb_bytes,
)

VALID_PDB = (
    "ATOM      1  N   ALA A   1      -2.362   4.101  -0.366  1.00  0.00           N\n"
    "ATOM      2  CA  ALA A   1      -2.069   3.109  -1.429  1.00  0.00           C\n"
    "END\n"
)


# -- filename sanitisation -------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("receptor.pdb", "receptor.pdb"),
        ("receptor.PDB", "receptor.pdb"),
        ("my protein.pdb", "my_protein.pdb"),
        ("", "structure.pdb"),
        (None, "structure.pdb"),
        ("no_extension", "no_extension.pdb"),
    ],
)
def test_safe_upload_name(raw, expected):
    assert safe_upload_name(raw) == expected


@pytest.mark.parametrize(
    "attack",
    [
        "../../etc/passwd",
        "..\\..\\windows\\system32\\config",
        "/etc/shadow",
        "....//....//etc/passwd",
    ],
)
def test_safe_upload_name_strips_traversal(attack):
    """A crafted filename must not retain any path separators."""
    name = safe_upload_name(attack)
    assert "/" not in name
    assert "\\" not in name
    assert not name.startswith(".")
    assert name.endswith(".pdb")


# -- payload validation ---------------------------------------------------


def test_validate_pdb_accepts_atom_records():
    assert "ATOM" in validate_pdb_bytes(VALID_PDB.encode())


def test_validate_pdb_rejects_empty():
    with pytest.raises(UploadError, match="empty"):
        validate_pdb_bytes(b"")


def test_validate_pdb_rejects_file_without_coordinates():
    """A .pdb with no ATOM/HETATM holds no structure, whatever it claims."""
    with pytest.raises(UploadError, match="No ATOM/HETATM"):
        validate_pdb_bytes(b"HEADER    PEPTIDE\nREMARK   1 nothing\nEND\n")


def test_validate_pdb_rejects_oversized():
    oversized = b"ATOM  " + b"x" * MAX_UPLOAD_BYTES
    with pytest.raises(UploadError, match="limit is"):
        validate_pdb_bytes(oversized)


def test_validate_pdb_rejects_binary():
    """
    Binary payloads are rejected — via the coordinate check, not the decode.

    The latin-1 fallback (kept for legacy PDB files with non-UTF-8 REMARK text)
    decodes any byte sequence, so arbitrary binary never fails decoding. The
    ATOM/HETATM requirement is what actually gates it.
    """
    with pytest.raises(UploadError, match="No ATOM/HETATM"):
        validate_pdb_bytes(bytes([0x80, 0x81, 0xFE, 0xFF]) * 10)


def test_validate_pdb_accepts_latin1():
    """Older PDB files sometimes carry non-UTF-8 bytes in REMARK text."""
    data = VALID_PDB.encode() + "REMARK  caf\xe9\n".encode("latin-1")
    assert validate_pdb_bytes(data)


# -- storage ---------------------------------------------------------------


def test_store_upload_writes_file(tmp_path):
    stored = store_upload(str(tmp_path), "user1", "receptor.pdb", VALID_PDB.encode())
    assert stored.is_file()
    assert stored.name.endswith("_receptor.pdb")
    assert upload_root(str(tmp_path)) in stored.parents


def test_store_upload_separates_users(tmp_path):
    a = store_upload(str(tmp_path), "alice", "r.pdb", VALID_PDB.encode())
    b = store_upload(str(tmp_path), "bob", "r.pdb", VALID_PDB.encode())
    assert a.parent != b.parent


def test_store_upload_does_not_overwrite(tmp_path):
    """Two uploads of the same name must both survive."""
    a = store_upload(str(tmp_path), "user1", "r.pdb", VALID_PDB.encode())
    b = store_upload(str(tmp_path), "user1", "r.pdb", VALID_PDB.encode())
    assert a != b
    assert a.is_file() and b.is_file()


def test_store_upload_confines_traversing_filename(tmp_path):
    stored = store_upload(
        str(tmp_path), "user1", "../../../../etc/passwd", VALID_PDB.encode()
    )
    assert upload_root(str(tmp_path)) in stored.parents


def test_store_upload_confines_traversing_user_id(tmp_path):
    stored = store_upload(str(tmp_path), "../../root", "r.pdb", VALID_PDB.encode())
    assert upload_root(str(tmp_path)) in stored.parents


def test_store_upload_rejects_invalid_payload(tmp_path):
    with pytest.raises(UploadError):
        store_upload(str(tmp_path), "user1", "r.pdb", b"not a structure")


# -- path confinement -----------------------------------------------------


@pytest.fixture
def roots(tmp_path, monkeypatch):
    monkeypatch.delenv("ALLOWED_INPUT_ROOTS", raising=False)
    demo = tmp_path / "repo" / "demo"
    demo.mkdir(parents=True)
    (demo / "sample.pdb").write_text(VALID_PDB)
    uploads = upload_root(str(tmp_path / "data"))
    uploads.mkdir(parents=True)
    (uploads / "uploaded.pdb").write_text(VALID_PDB)
    return {
        "repo": tmp_path / "repo",
        "data": tmp_path / "data",
        "demo": demo,
        "uploads": uploads,
        "list": allowed_input_roots(str(tmp_path / "data"), tmp_path / "repo"),
    }


def test_resolve_accepts_upload(roots):
    resolved = resolve_input_path(
        str(roots["uploads"] / "uploaded.pdb"), roots["list"], roots["repo"]
    )
    assert resolved == (roots["uploads"] / "uploaded.pdb").resolve()


def test_resolve_accepts_relative_demo_path(roots):
    """The bundled demo specs use repo-relative paths and must keep working."""
    resolved = resolve_input_path("demo/sample.pdb", roots["list"], roots["repo"])
    assert resolved == (roots["demo"] / "sample.pdb").resolve()


def test_resolve_rejects_absolute_outside_path(roots):
    with pytest.raises(UploadError, match="outside the permitted directories"):
        resolve_input_path("/etc/passwd", roots["list"], roots["repo"])


def test_resolve_rejects_traversal_out_of_allowed_root(roots):
    """Escaping via .. must be caught after resolution, not before."""
    escape = str(roots["uploads"] / ".." / ".." / ".." / "etc" / "passwd")
    with pytest.raises(UploadError, match="outside the permitted directories"):
        resolve_input_path(escape, roots["list"], roots["repo"])


def test_resolve_rejects_symlink_escape(roots, tmp_path):
    """A symlink planted inside an allowed root must not reach outside it."""
    secret = tmp_path / "secret.pdb"
    secret.write_text(VALID_PDB)
    link = roots["uploads"] / "link.pdb"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(UploadError, match="outside the permitted directories"):
        resolve_input_path(str(link), roots["list"], roots["repo"])


def test_resolve_rejects_missing_file(roots):
    with pytest.raises(UploadError, match="does not exist"):
        resolve_input_path("demo/absent.pdb", roots["list"], roots["repo"])


def test_resolve_rejects_empty_path(roots):
    with pytest.raises(UploadError, match="empty"):
        resolve_input_path("", roots["list"], roots["repo"])


def test_resolve_rejects_directory(roots):
    with pytest.raises(UploadError, match="does not exist"):
        resolve_input_path("demo", roots["list"], roots["repo"])


def test_allowed_roots_env_override(tmp_path, monkeypatch):
    custom_a = tmp_path / "shared_a"
    custom_b = tmp_path / "shared_b"
    custom_a.mkdir()
    custom_b.mkdir()
    monkeypatch.setenv(
        "ALLOWED_INPUT_ROOTS", os.pathsep.join([str(custom_a), str(custom_b)])
    )
    result = allowed_input_roots(str(tmp_path / "data"), tmp_path / "repo")
    assert result == [custom_a.resolve(), custom_b.resolve()]


def test_allowed_roots_default(tmp_path, monkeypatch):
    monkeypatch.delenv("ALLOWED_INPUT_ROOTS", raising=False)
    result = allowed_input_roots(str(tmp_path / "data"), tmp_path / "repo")
    assert upload_root(str(tmp_path / "data")) in result
