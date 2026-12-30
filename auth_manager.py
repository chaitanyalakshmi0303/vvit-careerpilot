"""
Authentication, Identity & Persistence Management for VVIT CareerPilot.
Supports:
- GitHub OAuth 2.0 Web Application Flow with HMAC-signed CSRF state verification
- Local PBKDF2-HMAC-SHA256 password hashing (200,000 iterations) with legacy SHA-256 verification
- SQLite persistent user profiles, app state (tracker, watchlist, OA scores), and safe migrations
"""

import os
import json
import time
import hmac
import hashlib
import secrets
import sqlite3
import contextlib
import urllib.parse
from typing import Dict, Any, Tuple, Optional

import requests

# Process-local fallback secret for signing OAuth state if OAUTH_STATE_SECRET is not set
_EPHEMERAL_STATE_SECRET = secrets.token_hex(32)
_PBKDF2_ITERATIONS = 200_000
_OAUTH_STATE_TTL_SEC = 600


def get_env_or_secret(key: str, default: str = "") -> str:
    """Safely reads a config value from environment variables or Streamlit secrets."""
    val = os.getenv(key, "").strip().strip('"').strip("'")
    if not val:
        try:
            import streamlit as st
            if hasattr(st, "secrets") and key in st.secrets:
                val = str(st.secrets[key]).strip().strip('"').strip("'")
        except Exception:
            pass
    return val or default


def get_db_path() -> str:
    """Returns the configured SQLite path (supports persistent volume mounts via CAREERPILOT_DB_PATH)."""
    override = get_env_or_secret("CAREERPILOT_DB_PATH", "")
    if override:
        parent = os.path.dirname(os.path.abspath(override))
        if parent:
            os.makedirs(parent, exist_ok=True)
        return override
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "users.db")


DB_PATH = get_db_path()


def get_github_client_id() -> str:
    return get_env_or_secret("GITHUB_CLIENT_ID", "")


def get_github_client_secret() -> str:
    return get_env_or_secret("GITHUB_CLIENT_SECRET", "")


def get_app_base_url() -> str:
    return get_env_or_secret("APP_BASE_URL", "http://localhost:8501").rstrip("/")


def _get_state_signing_key() -> bytes:
    configured = (
        get_env_or_secret("OAUTH_STATE_SECRET", "")
        or get_github_client_secret()
        or _EPHEMERAL_STATE_SECRET
    )
    return configured.encode("utf-8")


@contextlib.contextmanager
def _get_db():
    conn = sqlite3.connect(get_db_path(), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_auth_tables() -> None:
    with _get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT,
                salt TEXT,
                auth_provider TEXT DEFAULT 'email',
                college TEXT,
                branch TEXT,
                grad_year TEXT,
                target_role TEXT DEFAULT 'SDE',
                target_company TEXT DEFAULT 'Amazon',
                primary_stack TEXT DEFAULT '',
                profile_image TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Safe schema migration for existing SQLite files created before primary_stack existed
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "primary_stack" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN primary_stack TEXT DEFAULT '';")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_app_state (
                user_email TEXT NOT NULL,
                state_key TEXT NOT NULL,
                value_json TEXT NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_email, state_key)
            )
        """)
        conn.commit()


init_auth_tables()


# =============================================================================
# PASSWORD CRYPTOGRAPHY (PBKDF2-HMAC-SHA256)
# =============================================================================

def hash_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if not salt:
        salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${derived}", salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    """Verifies PBKDF2-HMAC-SHA256 hashes (and legacy single-round SHA-256 hashes if present)."""
    if not stored_hash or not salt:
        return False

    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$")
        if len(parts) != 3:
            return False
        try:
            iterations = int(parts[1])
        except ValueError:
            return False
        expected_hex = parts[2]
        computed_hex = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()
        return secrets.compare_digest(computed_hex, expected_hex)

    # Legacy single-round SHA-256 compatibility
    legacy_hash = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return secrets.compare_digest(legacy_hash, stored_hash)


# =============================================================================
# USER STORE OPERATIONS
# =============================================================================

def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    if not email:
        return None
    with _get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)",
            (email.strip(),),
        ).fetchone()
        return dict(row) if row else None


def create_user(
    email: str,
    name: str,
    password: Optional[str] = None,
    auth_provider: str = "email",
    college: str = "",
    branch: str = "",
    grad_year: str = "2026",
    target_role: str = "SDE",
    target_company: str = "Amazon",
    primary_stack: str = "",
    profile_image: str = "",
) -> Optional[Dict[str, Any]]:
    clean_email = email.strip().lower()
    pw_hash, salt = (None, None)
    if password:
        pw_hash, salt = hash_password(password)

    try:
        with _get_db() as conn:
            conn.execute("""
                INSERT INTO users (
                    email, name, password_hash, salt, auth_provider,
                    college, branch, grad_year, target_role, target_company,
                    primary_stack, profile_image
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_email,
                name.strip(),
                pw_hash,
                salt,
                auth_provider,
                college.strip(),
                branch.strip(),
                str(grad_year).strip(),
                target_role.strip() or "SDE",
                target_company.strip() or "Amazon",
                primary_stack.strip(),
                profile_image.strip(),
            ))
            conn.commit()
        return get_user_by_email(clean_email)
    except sqlite3.IntegrityError:
        return None


def update_user_profile(
    email: str,
    name: Optional[str] = None,
    college: Optional[str] = None,
    branch: Optional[str] = None,
    grad_year: Optional[str] = None,
    target_role: Optional[str] = None,
    target_company: Optional[str] = None,
    primary_stack: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Updates allowed profile fields in SQLite and returns the refreshed user row."""
    if not email:
        return None
    updates = {}
    if name is not None:
        updates["name"] = name.strip()
    if college is not None:
        updates["college"] = college.strip()
    if branch is not None:
        updates["branch"] = branch.strip()
    if grad_year is not None:
        updates["grad_year"] = str(grad_year).strip()
    if target_role is not None:
        updates["target_role"] = target_role.strip()
    if target_company is not None:
        updates["target_company"] = target_company.strip()
    if primary_stack is not None:
        updates["primary_stack"] = primary_stack.strip()

    if not updates:
        return get_user_by_email(email)

    set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
    params = list(updates.values()) + [email.strip()]
    with _get_db() as conn:
        conn.execute(
            f"UPDATE users SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE LOWER(email) = LOWER(?)",
            params,
        )
        conn.commit()
    return get_user_by_email(email)


# =============================================================================
# GENERIC PER-USER APP STATE PERSISTENCE
# =============================================================================

def save_user_state(user_email: str, state_key: str, value: Any) -> None:
    if not user_email or not state_key:
        return
    with _get_db() as conn:
        conn.execute("""
            INSERT INTO user_app_state (user_email, state_key, value_json, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_email, state_key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = CURRENT_TIMESTAMP
        """, (user_email.strip().lower(), state_key, json.dumps(value)))
        conn.commit()


def load_user_state(user_email: str, state_key: str, default: Any = None) -> Any:
    if not user_email or not state_key:
        return default
    with _get_db() as conn:
        row = conn.execute(
            "SELECT value_json FROM user_app_state WHERE LOWER(user_email) = LOWER(?) AND state_key = ?",
            (user_email.strip(), state_key),
        ).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value_json"])
    except Exception:
        return default


# =============================================================================
# GITHUB OAUTH 2.0 PIPELINE WITH HMAC-SIGNED CSRF STATE
# =============================================================================

def generate_oauth_state() -> str:
    """Generates a timestamped, HMAC-signed CSRF state token safe across redirects."""
    ts = str(int(time.time()))
    nonce = secrets.token_hex(12)
    payload = f"{ts}.{nonce}"
    sig = hmac.new(_get_state_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{payload}.{sig}"


def verify_oauth_state(state: str, expected_state: Optional[str] = None) -> bool:
    """Verifies CSRF state against session state (if present) or HMAC signature + TTL."""
    if not state:
        return False
    if expected_state and secrets.compare_digest(state, expected_state):
        return True
    parts = state.split(".")
    if len(parts) != 3:
        return False
    ts_str, nonce, sig = parts
    if not nonce or not sig:
        return False
    try:
        ts = int(ts_str)
    except ValueError:
        return False
    age = time.time() - ts
    if age < -30 or age > _OAUTH_STATE_TTL_SEC:
        return False
    payload = f"{ts_str}.{nonce}"
    expected_sig = hmac.new(_get_state_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return secrets.compare_digest(sig, expected_sig)


def get_github_auth_url(state: Optional[str] = None) -> Optional[str]:
    cid = get_github_client_id()
    if not cid:
        return None
    redirect_uri = f"{get_app_base_url()}/"
    state_token = state or generate_oauth_state()
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "scope": "read:user user:email",
        "state": state_token,
    }
    return f"https://github.com/login/oauth/authorize?{urllib.parse.urlencode(params)}"


def handle_oauth_callback(
    code: str,
    state: str,
    expected_state: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Validates CSRF state and exchanges GitHub authorization code for user profile."""
    if not verify_oauth_state(state, expected_state=expected_state):
        return None, "Invalid or expired OAuth state token (possible CSRF). Please try signing in again."

    cid = get_github_client_id()
    csec = get_github_client_secret()
    if not cid or not csec:
        return None, "GitHub OAuth credentials are not configured on this deployment."

    token_url = "https://github.com/login/oauth/access_token"
    token_payload = {
        "client_id": cid,
        "client_secret": csec,
        "code": code,
        "redirect_uri": f"{get_app_base_url()}/",
    }
    headers = {"Accept": "application/json"}

    try:
        t_res = requests.post(token_url, json=token_payload, headers=headers, timeout=12)
        if not t_res.ok:
            return None, f"GitHub token endpoint returned HTTP {t_res.status_code}."
        t_data = t_res.json()
        access_token = t_data.get("access_token")

        if not access_token:
            return None, t_data.get("error_description", "Failed to retrieve access token from GitHub.")

        auth_headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
        u_res = requests.get("https://api.github.com/user", headers=auth_headers, timeout=12)
        if not u_res.ok:
            return None, f"GitHub user profile endpoint returned HTTP {u_res.status_code}."
        u_data = u_res.json()

        email = u_data.get("email")
        if not email:
            e_res = requests.get("https://api.github.com/user/emails", headers=auth_headers, timeout=12)
            if e_res.ok:
                emails_payload = e_res.json()
                if isinstance(emails_payload, list):
                    for item in emails_payload:
                        if isinstance(item, dict) and item.get("primary") and item.get("verified"):
                            email = item.get("email")
                            break

        if not email:
            login = u_data.get("login") or "github-user"
            email = f"{login}@users.noreply.github.com"

        name = u_data.get("name") or u_data.get("login") or "Developer"
        avatar = u_data.get("avatar_url", "")

        existing = get_user_by_email(email)
        if existing:
            return existing, None

        new_user = create_user(
            email=email,
            name=name,
            auth_provider="github",
            profile_image=avatar,
            target_role="SDE",
        )
        return new_user, None

    except requests.exceptions.RequestException as exc:
        return None, f"Network error during GitHub authentication: {type(exc).__name__}"
    except ValueError:
        return None, "Received invalid JSON response from GitHub."
