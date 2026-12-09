from __future__ import annotations

import hashlib
import os
import re
import secrets
import uuid
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import UserAccount, UserSession, get_db, utc_now

SESSION_COOKIE = "proofpath_session"
CSRF_COOKIE = "proofpath_csrf"
SESSION_TTL = timedelta(days=14)
_PASSWORD_HASHER = PasswordHasher()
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


def _cookie_secure() -> bool:
    configured = os.getenv("SESSION_COOKIE_SECURE", "true").strip().casefold()
    return configured not in {"0", "false", "no"}


def _set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    secure = _cookie_secure()
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=False,
        secure=secure,
        samesite="lax",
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
    token = request.cookies.get(SESSION_COOKIE)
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
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf_token = request.headers.get("X-CSRF-Token", "")
        if not csrf_token or not secrets.compare_digest(_token_hash(csrf_token), session.csrf_token_hash):
            raise HTTPException(status_code=403, detail="A valid X-CSRF-Token header is required.")

    user = db.get(UserAccount, session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Authentication session is invalid or expired.")
    return user


def get_optional_current_user(request: Request, db: Session = Depends(get_db)) -> UserAccount | None:
    if not request.cookies.get(SESSION_COOKIE):
        return None
    return get_current_user(request, db)


@router.post("/register", status_code=201)
def register(payload: Credentials, response: Response, db: Session = Depends(get_db)) -> dict[str, object]:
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
def login(payload: Credentials, response: Response, db: Session = Depends(get_db)) -> dict[str, object]:
    user = db.scalar(select(UserAccount).where(UserAccount.normalized_email == payload.email))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    try:
        password_matches = _PASSWORD_HASHER.verify(user.password_hash, payload.password)
    except (VerificationError, InvalidHashError):
        password_matches = False
    if not password_matches:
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
    return _user_payload(user, request.cookies.get(CSRF_COOKIE, ""))


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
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
    response.delete_cookie(SESSION_COOKIE, path="/", secure=_cookie_secure(), httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=_cookie_secure(), httponly=False, samesite="lax")
    response.status_code = 204
    return response
