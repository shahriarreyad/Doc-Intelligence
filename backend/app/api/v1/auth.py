"""Authentication endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import auth_rate_limit, get_current_user, require_admin
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import User, UserRole
from app.schemas.api import RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    # Plain string on purpose: credentials are checked against stored accounts, and strict
    # RFC/deliverability validation would lock out accounts on reserved domains (e.g. *.local).
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


def _token(user: User) -> TokenResponse:
    return TokenResponse(access_token=create_access_token(str(user.id), {"role": user.role}),
                         user=UserOut.model_validate(user))


def _authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalars(select(User).where(func.lower(User.email) == email.lower())).first()
    if user is None or not verify_password(password, user.hashed_password) or not user.is_active:
        raise AppError(401, "invalid_credentials", "Incorrect email or password")
    return user


@router.post("/register", response_model=TokenResponse, status_code=201, dependencies=[Depends(auth_rate_limit)])
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Create an account. The very first account becomes admin; later ones are reviewers."""
    settings = get_settings()
    user_count = db.scalar(select(func.count()).select_from(User)) or 0
    if not settings.allow_registration and user_count > 0:
        raise AppError(403, "registration_disabled", "Self-registration is disabled")
    if db.scalars(select(User).where(func.lower(User.email) == body.email.lower())).first():
        raise AppError(409, "email_taken", "An account with this email already exists")
    user = User(email=body.email.lower(), full_name=body.full_name, hashed_password=hash_password(body.password),
                role=UserRole.ADMIN.value if user_count == 0 else UserRole.REVIEWER.value)
    db.add(user)
    db.commit()
    return _token(user)


@router.get("/demo")
def demo_account() -> dict:
    """Public demo credentials (reviewer role), configured on the server; disabled when unset."""
    s = get_settings()
    if not (s.demo_account_email and s.demo_account_password):
        return {"enabled": False}
    return {"enabled": True, "email": s.demo_account_email.lower(), "password": s.demo_account_password,
            "role": UserRole.REVIEWER.value}


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(auth_rate_limit)])
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return _token(_authenticate(db, body.email, body.password))


@router.post("/token", include_in_schema=True, dependencies=[Depends(auth_rate_limit)])
def token(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)) -> dict[str, str]:
    """OAuth2 password flow (used by the Swagger "Authorize" button)."""
    user = _authenticate(db, form.username, form.password)
    return {"access_token": create_access_token(str(user.id), {"role": user.role}), "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


class RoleUpdate(BaseModel):
    role: UserRole


@router.get("/users", response_model=list[UserOut], dependencies=[Depends(require_admin)])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at)))


@router.patch("/users/{user_id}/role", response_model=UserOut, dependencies=[Depends(require_admin)])
def set_role(user_id: uuid.UUID, body: RoleUpdate, db: Session = Depends(get_db)) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "not_found", "User not found")
    user.role = body.role.value
    db.commit()
    return user
