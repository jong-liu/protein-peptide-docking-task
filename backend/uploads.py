"""
Structure upload handling and input-path confinement.

Two responsibilities:

1. **Accept uploads.** The job contract (``ReceptorSpec.path`` /
   ``PeptideSpec.path``) names a *server-side* file, but the web client holds
   the user's structure on their own machine. Without an upload step the
   frontend can only send a filename, which the pipeline then fails to open --
   so this module stores the bytes and hands back a path the job spec can use.

2. **Confine those paths.** Because ``path`` is attacker-controlled JSON that
   the pipeline opens directly, an authenticated user could otherwise point a
   job at any file on the server and have it parsed, with contents surfacing
   through error messages. :func:`resolve_input_path` restricts job inputs to
   an allow-list of roots.
"""

import os
import re
import uuid
from pathlib import Path
from typing import Iterable, Optional

# A PDB file of real size is a few MB; 64 MB is generous for a large complex
# while still bounding what one request can write to disk.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024

# Coordinate records. A file without any of these holds no structure, whatever
# its extension claims.
_COORD_PREFIXES = ("ATOM", "HETATM")

# Conservative filename charset. Everything else is replaced, so a crafted
# name cannot escape the upload directory or confuse downstream tooling.
_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]")


class UploadError(Exception):
    """Raised when an upload is rejected."""


def safe_upload_name(filename: Optional[str]) -> str:
    """
    Reduce a client-supplied filename to a safe basename ending in ``.pdb``.

    Only the basename is kept, so ``../../etc/passwd`` becomes ``passwd.pdb``;
    the stored name is additionally prefixed with a random token by
    :func:`store_upload`, so collisions and guessing are not a concern.
    """
    candidate = os.path.basename(filename or "").strip()
    # Strip any residual separators a crafted name may still carry.
    candidate = candidate.replace("\\", "/").split("/")[-1]
    candidate = _UNSAFE_CHARS.sub("_", candidate)
    candidate = candidate.lstrip(".") or "structure"

    stem = candidate[:-4] if candidate.lower().endswith(".pdb") else candidate
    stem = stem[:80] or "structure"
    return f"{stem}.pdb"


def validate_pdb_bytes(data: bytes) -> str:
    """
    Check that ``data`` is a decodable PDB file with coordinates.

    Returns the decoded text.

    Raises:
        UploadError: If the payload is empty, oversized, not text, or holds no
            ATOM/HETATM records.
    """
    if not data:
        raise UploadError("Uploaded file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(
            f"Uploaded file is {len(data)} bytes; the limit is {MAX_UPLOAD_BYTES}"
        )

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise UploadError("Uploaded file is not text; expected a PDB file") from exc

    if not any(line.startswith(_COORD_PREFIXES) for line in text.splitlines()):
        raise UploadError(
            "No ATOM/HETATM records found; this does not look like a PDB "
            "structure file"
        )
    return text


def upload_root(data_dir: str) -> Path:
    """Directory uploads are stored under."""
    return Path(data_dir).resolve() / "uploads"


def store_upload(
    data_dir: str,
    user_id: str,
    filename: Optional[str],
    data: bytes,
) -> Path:
    """
    Validate and store an uploaded structure.

    Files are kept per user and prefixed with a random token, so two uploads of
    the same name never overwrite each other.

    Returns the stored file's absolute path.

    Raises:
        UploadError: If the payload is not an acceptable PDB file.
    """
    text = validate_pdb_bytes(data)

    safe_user = _UNSAFE_CHARS.sub("_", str(user_id)) or "unknown"
    target_dir = upload_root(data_dir) / safe_user
    target_dir.mkdir(parents=True, exist_ok=True)

    name = f"{uuid.uuid4().hex[:12]}_{safe_upload_name(filename)}"
    target = target_dir / name
    target.write_text(text)
    return target


def allowed_input_roots(data_dir: str, repo_root: Path) -> list[Path]:
    """
    Roots a job input path may live under.

    Defaults to the upload directory plus the repository's ``demo/`` folder, so
    the bundled example jobs keep working. ``ALLOWED_INPUT_ROOTS`` (os.pathsep
    separated) replaces the default, which is how a deployment points at shared
    cluster storage.
    """
    configured = os.environ.get("ALLOWED_INPUT_ROOTS", "").strip()
    if configured:
        roots = [Path(p).expanduser() for p in configured.split(os.pathsep) if p.strip()]
    else:
        roots = [upload_root(data_dir), repo_root / "demo"]

    resolved = []
    for root in roots:
        try:
            resolved.append(root.resolve())
        except OSError:
            continue
    return resolved


def resolve_input_path(
    raw_path: str,
    allowed_roots: Iterable[Path],
    base_dir: Optional[Path] = None,
) -> Path:
    """
    Resolve a job-spec input path and verify it lies inside an allowed root.

    Relative paths are taken against ``base_dir`` (the repository root), which
    is what the bundled ``demo/...`` specs rely on.

    Raises:
        UploadError: If the path escapes every allowed root, or does not exist.
            Symlinks are resolved before the check, so a link planted inside an
            allowed root cannot be used to reach outside it.
    """
    if not raw_path or not str(raw_path).strip():
        raise UploadError("Input path is empty")

    candidate = Path(str(raw_path)).expanduser()
    if not candidate.is_absolute() and base_dir is not None:
        candidate = Path(base_dir) / candidate

    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise UploadError(f"Cannot resolve input path: {raw_path}") from exc

    roots = list(allowed_roots)
    if not any(resolved == root or root in resolved.parents for root in roots):
        raise UploadError(
            f"Input path is outside the permitted directories: {raw_path}. "
            "Upload the structure via POST /api/upload, or set "
            "ALLOWED_INPUT_ROOTS on the server to permit another location."
        )

    if not resolved.is_file():
        raise UploadError(f"Input file does not exist: {raw_path}")

    return resolved
