"""
Authentication module for Protein-Peptide Docking Platform.

Handles:
- JWT token generation and validation
- Password hashing (SHA-256 with salt)
- Role-based access control (user/admin)
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps
from typing import Dict, Optional

import jwt
from flask import current_app, request, jsonify

# Key under which api_server stores its AuthManager on the Flask app config.
AUTH_MANAGER_CONFIG_KEY = "AUTH_MANAGER"


def _get_auth_manager():
    """Fetch the AuthManager from the active Flask app.

    It is read from app.config rather than from the view's kwargs: Flask calls a
    view with the URL rule's parameters only, so a decorator can never find an
    "auth_manager" kwarg there — the previous approach made every authenticated
    endpoint return HTTP 500.
    """
    return current_app.config.get(AUTH_MANAGER_CONFIG_KEY)


class AuthManager:
    """JWT and password management."""

    def __init__(self, jwt_secret: str):
        self.jwt_secret = jwt_secret

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash password with SHA-256 and random salt."""
        salt = secrets.token_hex(16)
        hashed = hashlib.sha256((salt + password).encode()).hexdigest()
        return f"{salt}:{hashed}"

    @staticmethod
    def verify_password(stored_hash: str, provided_password: str) -> bool:
        """Verify password against stored hash."""
        try:
            salt, hashed = stored_hash.split(":", 1)
            provided_hash = hashlib.sha256((salt + provided_password).encode()).hexdigest()
            return provided_hash == hashed
        except Exception:
            return False

    def generate_token(self, user_id: str, username: str, role: str = "user") -> str:
        """Generate JWT token with 24-hour expiry."""
        payload = {
            "user_id": user_id,
            "username": username,
            "role": role,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(hours=24),
        }
        return jwt.encode(payload, self.jwt_secret, algorithm="HS256")

    def verify_token(self, token: str) -> Optional[Dict]:
        """Verify and decode JWT token."""
        try:
            payload = jwt.decode(token, self.jwt_secret, algorithms=["HS256"])
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None


def require_auth(f):
    """Decorator: require valid JWT token."""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = None
        if "Authorization" in request.headers:
            auth_header = request.headers["Authorization"]
            try:
                token = auth_header.split(" ")[1]
            except IndexError:
                return jsonify({"error": "Invalid authorization header"}), 401

        if not token:
            return jsonify({"error": "Missing authorization token"}), 401

        auth_manager = _get_auth_manager()
        if not auth_manager:
            return jsonify({"error": "Internal error: auth_manager not configured"}), 500

        payload = auth_manager.verify_token(token)
        if not payload:
            return jsonify({"error": "Invalid or expired token"}), 401

        # Pass user info to route handler
        request.user = payload
        return f(*args, **kwargs)

    return decorated_function


def require_admin(f):
    """Decorator: require admin role."""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not hasattr(request, "user") or request.user.get("role") != "admin":
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)

    return decorated_function
