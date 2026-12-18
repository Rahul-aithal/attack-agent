"""Researcher accounts and cookie sessions.

Passwords are hashed with ``hashlib.scrypt`` (standard library, memory-hard) and a per-password
random salt; only the hash is stored. (argon2 was the roadmap's suggestion; scrypt keeps this
dependency-free and can be swapped for argon2-cffi later without a schema change.) Cookie sessions
are random opaque tokens in the ``auth_sessions`` table, pruned when they expire.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta

from sqlmodel import Session as DBSession
from sqlmodel import select

from attack_agent.config import Settings, get_settings
from attack_agent.storage.models import AuthSession, Researcher
from attack_agent.storage.repository import get_engine

_N, _R, _P, _DK = 2**14, 8, 1, 32  # scrypt cost (~16 MB); fine for interactive logins
TOKEN_BYTES = 32


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DK)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64),
                            n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def normalise_username(username: str) -> str:
    return (username or "").strip().lower()


def count_researchers(settings: Settings | None = None) -> int:
    with DBSession(get_engine(settings or get_settings())) as db:
        return len(db.exec(select(Researcher)).all())


def list_researchers(settings: Settings | None = None) -> list[dict]:
    with DBSession(get_engine(settings or get_settings())) as db:
        return [
            {"username": r.username, "role": r.role, "created_at": r.created_at.isoformat()}
            for r in db.exec(select(Researcher)).all()
        ]


def create_researcher(
    username: str, password: str, role: str = "researcher", settings: Settings | None = None
) -> dict:
    username = normalise_username(username)
    if not username or not password:
        raise ValueError("username and password are required")
    role = "admin" if role == "admin" else "researcher"
    with DBSession(get_engine(settings or get_settings())) as db:
        row = db.get(Researcher, username)
        if row is None:
            row = Researcher(username=username, password_hash=hash_password(password), role=role)
            db.add(row)
        else:  # update password / role
            row.password_hash = hash_password(password)
            row.role = role
            db.add(row)
        db.commit()
    return {"username": username, "role": role}


def delete_researcher(username: str, settings: Settings | None = None) -> bool:
    username = normalise_username(username)
    with DBSession(get_engine(settings or get_settings())) as db:
        row = db.get(Researcher, username)
        if row is None:
            return False
        db.delete(row)
        for sess in db.exec(select(AuthSession).where(AuthSession.username == username)).all():
            db.delete(sess)
        db.commit()
        return True


def authenticate(username: str, password: str, settings: Settings | None = None) -> dict | None:
    username = normalise_username(username)
    with DBSession(get_engine(settings or get_settings())) as db:
        row = db.get(Researcher, username)
    if row is None:
        verify_password(password, hash_password("x"))  # constant-ish time for unknown users
        return None
    if not verify_password(password, row.password_hash):
        return None
    return {"username": row.username, "role": row.role}


def create_auth_session(
    username: str, role: str, ttl_hours: float, settings: Settings | None = None
) -> str:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    expires = datetime.now(UTC) + timedelta(hours=max(0.1, ttl_hours))
    with DBSession(get_engine(settings or get_settings())) as db:
        db.add(AuthSession(token=token, username=username, role=role, expires_at=expires))
        db.commit()
    return token


def resolve_auth_session(token: str, settings: Settings | None = None) -> dict | None:
    if not token:
        return None
    with DBSession(get_engine(settings or get_settings())) as db:
        row = db.get(AuthSession, token)
        if row is None:
            return None
        expires = row.expires_at
        if expires.tzinfo is None:  # SQLite returns naive datetimes
            expires = expires.replace(tzinfo=UTC)
        if expires < datetime.now(UTC):
            db.delete(row)
            db.commit()
            return None
        return {"username": row.username, "role": row.role}


def delete_auth_session(token: str, settings: Settings | None = None) -> None:
    if not token:
        return
    with DBSession(get_engine(settings or get_settings())) as db:
        row = db.get(AuthSession, token)
        if row is not None:
            db.delete(row)
            db.commit()


def ensure_seed_admin(settings: Settings | None = None) -> None:
    """Create the first admin from settings when there are no accounts yet."""
    settings = settings or get_settings()
    if not settings.admin_password or count_researchers(settings) > 0:
        return
    create_researcher(settings.admin_username, settings.admin_password, "admin", settings)
