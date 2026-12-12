from __future__ import annotations

import hashlib
import os
import re
import secrets
import threading
import time
import uuid
from collections import deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import UserAccount, UserSession, get_db, utc_now

_SESSION_COOKIE_BASE = "proofpath_session"
_CSRF_COOKIE_BASE = "proofpath_csrf"
SESSION_TTL = timedelta(days=14)
SESSION_IDLE_TTL = timedelta(minutes=30)
_PASSWORD_HASHER = PasswordHasher()
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
_LOGIN_ATTEMPTS: dict[tuple[str, str], deque[float]] = {}
_LOGIN_ATTEMPTS_LOCK = threading.Lock()
router = APIRouter(prefix="/api/auth", tags=["authentication"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("A valid email address is required.")
        return normalized


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _is_production() -> bool:
    return os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "")).strip().casefold() == "production"


def _cookie_names() -> tuple[str, str]:
    prefix = "__Host-" if _is_production() else ""
    return f"{prefix}{_SESSION_COOKIE_BASE}", f"{prefix}{_CSRF_COOKIE_BASE}"


SESSION_COOKIE, CSRF_COOKIE = _cookie_names()


def _cookie_secure() -> bool:
    configured = os.getenv("SESSION_COOKIE_SECURE", "true").strip().casefold()
    secure = configured not in {"0", "false", "no"}
    if _is_production() and not secure:
        raise RuntimeError("SESSION_COOKIE_SECURE must be true in production.")
    return secure


def _cookie_samesite() -> str:
    configured = os.getenv("SESSION_COOKIE_SAMESITE", "lax").strip().casefold()
    if configured not in {"lax", "strict", "none"}:
        raise RuntimeError("SESSION_COOKIE_SAMESITE must be lax, strict, or none.")
    if configured == "none" and not _cookie_secure():
        raise RuntimeError("SameSite=None cookies require SESSION_COOKIE_SECURE=true.")
    return configured


def _configured_origins() -> set[str]:
    return {
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    }


def _validate_auth_request(request: Request, db: Session) -> None:
    origin = request.headers.get("Origin")
    if origin is not None and origin not in _configured_origins():
        raise HTTPException(status_code=403, detail="This request origin is not allowed.")

    session_token = request.cookies.get(_cookie_names()[0])
    if not session_token:
        return
    session = db.scalar(
        select(UserSession).where(
            UserSession.session_token_hash == _token_hash(session_token),
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        return
    now = utc_now()
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=now.tzinfo)
    if expires_at <= now:
        return
    csrf_token = request.headers.get("X-CSRF-Token", "")
    if not csrf_token or not secrets.compare_digest(_token_hash(csrf_token), session.csrf_token_hash):
        raise HTTPException(status_code=403, detail="A valid X-CSRF-Token header is required.")


def _enforce_login_rate_limit(request: Request, email: str) -> None:
    limit = max(1, int(os.getenv("LOGIN_RATE_LIMIT", "5")))
    window_seconds = max(1, int(os.getenv("LOGIN_RATE_WINDOW_SECONDS", "60")))
    client_ip = request.client.host if request.client else "unknown"
    key = (client_ip, email)
    now = time.monotonic()
    with _LOGIN_ATTEMPTS_LOCK:
        attempts = _LOGIN_ATTEMPTS.setdefault(key, deque())
        while attempts and now - attempts[0] >= window_seconds:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
        attempts.append(now)


def _set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    secure = _cookie_secure()
    samesite = _cookie_samesite()
    session_cookie, csrf_cookie = _cookie_names()
    response.set_cookie(
        session_cookie,
        session_token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        csrf_cookie,
        csrf_token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
    )


def _create_session(db: Session, user: UserAccount, response: Response) -> str:
    session_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    db.add(UserSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        session_token_hash=_token_hash(session_token),
        csrf_token_hash=_token_hash(csrf_token),
        expires_at=utc_now() + SESSION_TTL,
        last_seen_at=utc_now(),
    ))
    db.commit()
    _set_session_cookies(response, session_token, csrf_token)
    return csrf_token


def _user_payload(user: UserAccount, csrf_token: str) -> dict[str, object]:
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "created_at": user.created_at.isoformat(),
        },
        "csrf_token": csrf_token,
    }


def get_current_user(request: Request, db: Session = Depends(get_db)) -> UserAccount:
    token = request.cookies.get(_cookie_names()[0])
    if not token:
        raise HTTPException(status_code=401, detail="Authentication is required.")
    session = db.scalar(
        select(UserSession).where(
            UserSession.session_token_hash == _token_hash(token),
            UserSession.revoked_at.is_(None),
        )
    )
    now = utc_now()
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=now.tzinfo)
    if expires_at <= now:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")

    last_seen_at = session.last_seen_at or session.created_at
    if last_seen_at.tzinfo is None:
        last_seen_at = last_seen_at.replace(tzinfo=now.tzinfo)
    if last_seen_at + SESSION_IDLE_TTL <= now:
        session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf_token = request.headers.get("X-CSRF-Token", "")
        if not csrf_token or not secrets.compare_digest(_token_hash(csrf_token), session.csrf_token_hash):
            raise HTTPException(status_code=403, detail="A valid X-CSRF-Token header is required.")

    user = db.get(UserAccount, session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")
    session.last_seen_at = now
    db.commit()
    return user


def get_optional_current_user(request: Request, db: Session = Depends(get_db)) -> UserAccount | None:
    if not request.cookies.get(_cookie_names()[0]):
        return None
    return get_current_user(request, db)


@router.post("/register", status_code=201)
def register(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    _validate_auth_request(request, db)
    if db.scalar(select(UserAccount.id).where(UserAccount.normalized_email == payload.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = UserAccount(
        id=str(uuid.uuid4()),
        email=payload.email,
        normalized_email=payload.email,
        password_hash=_PASSWORD_HASHER.hash(payload.password),
    )
    db.add(user)
    try:
        db.flush()
        csrf_token = _create_session(db, user, response)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    return _user_payload(user, csrf_token)


@router.post("/login")
def login(
    payload: Credentials,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    _validate_auth_request(request, db)
    _enforce_login_rate_limit(request, payload.email)
    user = db.scalar(select(UserAccount).where(UserAccount.normalized_email == payload.email))
    password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    try:
        password_matches = _PASSWORD_HASHER.verify(password_hash, payload.password)
    except (VerificationError, InvalidHashError):
        password_matches = False
    if user is None or not user.is_active or not password_matches:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    if _PASSWORD_HASHER.check_needs_rehash(user.password_hash):
        user.password_hash = _PASSWORD_HASHER.hash(payload.password)
    csrf_token = _create_session(db, user, response)
    return _user_payload(user, csrf_token)


@router.get("/me")
def current_user(
    request: Request,
    user: UserAccount = Depends(get_current_user),
) -> dict[str, object]:
    return _user_payload(user, request.cookies.get(_cookie_names()[1], ""))


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    token = request.cookies.get(_cookie_names()[0])
    session = db.scalar(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.session_token_hash == _token_hash(token or ""),
            UserSession.revoked_at.is_(None),
        )
    )
    if session is not None:
        session.revoked_at = utc_now()
        db.commit()
    samesite = _cookie_samesite()
    session_cookie, csrf_cookie = _cookie_names()
    response.delete_cookie(session_cookie, path="/", secure=_cookie_secure(), httponly=True, samesite=samesite)
    response.delete_cookie(csrf_cookie, path="/", secure=_cookie_secure(), httponly=False, samesite=samesite)
    response.status_code = 204
    return response
