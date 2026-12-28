import uuid
from datetime import datetime, timedelta, timezone
import httpx
from fastapi import APIRouter, Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    hash_password,
    verify_password,
    needs_rehash,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_token,
)
from app.core.dependencies import get_current_user, AuthenticatedUserContext
from app.models.user import User, UserRole, RefreshToken, RevokedAccessToken
from app.models.notification import NotificationPreference
from app.models.audit import AuditLog
from app.schemas.auth import (
    UserRegister,
    UserLogin,
    TokenResponse,
    UserResponse,
    RoleInfo,
    ProfileUpdate,
    PasswordChange,
    RefreshTokenRequest,
    LogoutRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
_bearer_optional = HTTPBearer(auto_error=False)


def _issue_session_tokens(user_id: str, role: str, dept_id: str | None, db: Session) -> tuple[str, str]:
    access_tok = create_access_token(subject=user_id, role=role, department_id=dept_id)
    refresh_tok, refresh_jti, refresh_exp = create_refresh_token(subject=user_id)
    db.add(
        RefreshToken(
            id=refresh_jti,
            user_id=user_id,
            token_hash=hash_token(refresh_tok),
            expires_at=refresh_exp,
        )
    )
    db.commit()
    return access_tok, refresh_tok


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegister, db: Session = Depends(get_db)):
    # Check for existing email
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email address already exists.",
        )

    # Create new user
    user = User(
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        preferred_language=payload.preferred_language,
        phone_number=payload.phone_number,
        account_status="active",
    )
    db.add(user)
    db.flush()

    # Assign default "citizen" role
    user_role = UserRole(user_id=user.id, role="citizen", department_id=None)
    db.add(user_role)

    # Initialize notification preferences
    pref = NotificationPreference(
        user_id=user.id,
        email_enabled=True,
        sms_enabled=bool(payload.phone_number),
        in_app_enabled=True,
        preferred_language=payload.preferred_language,
    )
    db.add(pref)

    # Audit log
    audit = AuditLog(actor_id=user.id, action="USER_REGISTERED", entity_type="user", entity_id=user.id)
    db.add(audit)

    db.commit()
    db.refresh(user)

    # Generate JWT access + refresh tokens
    token, refresh_token = _issue_session_tokens(user.id, "citizen", None, db)
    user_resp = UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        phone_number=user.phone_number,
        account_status=user.account_status,
        roles=[RoleInfo(role="citizen", department_id=None)],
        created_at=user.created_at,
    )
    return TokenResponse(access_token=token, refresh_token=refresh_token, token_type="bearer", user=user_resp)


@router.post("/login", response_model=TokenResponse)
def login_user(payload: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )

    if user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been suspended or deactivated.",
        )

    # Transparently upgrade legacy password hashes to Argon2id
    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        db.commit()

    roles = db.query(UserRole).filter(UserRole.user_id == user.id).all()
    primary_role = roles[0].role if roles else "citizen"
    dept_id = roles[0].department_id if roles else None

    token, refresh_token = _issue_session_tokens(user.id, primary_role, dept_id, db)

    role_infos = [RoleInfo(role=r.role, department_id=r.department_id) for r in roles]
    user_resp = UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        phone_number=user.phone_number,
        account_status=user.account_status,
        roles=role_infos,
        created_at=user.created_at,
    )
    return TokenResponse(access_token=token, refresh_token=refresh_token, token_type="bearer", user=user_resp)


class GoogleAuthRequest(BaseModel):
    supabase_access_token: str


@router.post("/google", response_model=TokenResponse)
async def google_oauth_login(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    """Verify a Supabase Google OAuth access token and log in or register the citizen without duplicates."""
    verified_email: str | None = None
    verified_name: str | None = None

    # 1. Try Supabase JWKS (ES256 / RS256 public key verification - works without ANON_KEY)
    if settings.SUPABASE_URL:
        try:
            from jose import jwt as jose_jwt, jwk as jose_jwk

            header = jose_jwt.get_unverified_header(payload.supabase_access_token)
            kid = header.get("kid")
            alg = header.get("alg", "ES256")
            async with httpx.AsyncClient(timeout=10.0) as client:
                jwks_resp = await client.get(
                    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
                )
            if jwks_resp.status_code == 200:
                keys = jwks_resp.json().get("keys", [])
                matching_key = next((k for k in keys if not kid or k.get("kid") == kid), None)
                if matching_key:
                    pub_key = jose_jwk.construct(matching_key)
                    claims = jose_jwt.decode(
                        payload.supabase_access_token,
                        pub_key,
                        algorithms=[alg],
                        options={"verify_aud": False},
                    )
                    verified_email = (claims.get("email") or "").strip().lower()
                    meta = claims.get("user_metadata") or {}
                    verified_name = meta.get("full_name") or meta.get("name")
        except Exception:
            pass

    # 2. Fallback: Supabase /auth/v1/user if ANON_KEY is configured
    if not verified_email and settings.SUPABASE_URL and settings.SUPABASE_ANON_KEY:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user",
                    headers={
                        "Authorization": f"Bearer {payload.supabase_access_token}",
                        "apikey": settings.SUPABASE_ANON_KEY,
                    },
                )
            if resp.status_code == 200:
                uinfo = resp.json()
                verified_email = (uinfo.get("email") or "").strip().lower()
                meta = uinfo.get("user_metadata") or {}
                verified_name = meta.get("full_name") or meta.get("name")
        except Exception:
            pass

    # 3. Fallback: HS256 using SUPABASE_JWT_SECRET
    if not verified_email and settings.SUPABASE_JWT_SECRET:
        try:
            from jose import jwt as jose_jwt

            claims = jose_jwt.decode(
                payload.supabase_access_token,
                settings.SUPABASE_JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
                options={"verify_aud": False},
            )
            verified_email = (claims.get("email") or "").strip().lower()
            meta = claims.get("user_metadata") or {}
            verified_name = meta.get("full_name") or meta.get("name")
        except Exception:
            verified_email = None

    if not verified_email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not verify Google/Supabase session token.",
        )

    user = db.query(User).filter(User.email == verified_email).first()
    if not user:
        display_name = (verified_name or verified_email.split("@")[0]).strip()
        user = User(
            email=verified_email,
            hashed_password=hash_password(uuid.uuid4().hex),
            full_name=display_name,
            preferred_language="en",
            account_status="active",
        )
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role="citizen", department_id=None))
        db.add(NotificationPreference(user_id=user.id, email_enabled=True, sms_enabled=False, in_app_enabled=True, preferred_language="en"))
        db.add(AuditLog(actor_id=user.id, action="USER_GOOGLE_REGISTERED", entity_type="user", entity_id=user.id))
        db.commit()
        db.refresh(user)

    roles = db.query(UserRole).filter(UserRole.user_id == user.id).all()
    primary_role = roles[0].role if roles else "citizen"
    dept_id = roles[0].department_id if roles else None
    token, refresh_token = _issue_session_tokens(user.id, primary_role, dept_id, db)

    return TokenResponse(
        access_token=token,
        refresh_token=refresh_token,
        token_type="bearer",
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            preferred_language=user.preferred_language,
            phone_number=user.phone_number,
            account_status=user.account_status,
            roles=[RoleInfo(role=r.role, department_id=r.department_id) for r in roles],
            created_at=user.created_at,
        ),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: AuthenticatedUserContext = Depends(get_current_user)):
    user = current_user.user
    role_infos = [RoleInfo(role=r.role, department_id=r.department_id) for r in current_user.roles]
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        phone_number=user.phone_number,
        account_status=user.account_status,
        roles=role_infos,
        created_at=user.created_at,
    )


@router.patch("/me/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdate,
    current_user: AuthenticatedUserContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = current_user.user
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.preferred_language is not None:
        user.preferred_language = payload.preferred_language
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number

    db.commit()
    db.refresh(user)

    role_infos = [RoleInfo(role=r.role, department_id=r.department_id) for r in current_user.roles]
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        phone_number=user.phone_number,
        account_status=user.account_status,
        roles=role_infos,
        created_at=user.created_at,
    )


@router.post("/me/change-password")
def change_password(
    payload: PasswordChange,
    current_user: AuthenticatedUserContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = current_user.user
    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password verification failed.",
        )

    user.hashed_password = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password updated successfully."}


@router.post("/refresh", response_model=TokenResponse)
def refresh_access_token(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
    """Rotates a valid refresh token and issues a new access + refresh token pair."""
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    if not decoded:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    token_digest = hash_token(payload.refresh_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_digest).first()
    now = datetime.now(timezone.utc)

    if not stored:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token not recognized.")

    # Reuse detection: if already revoked, revoke all active refresh tokens for this user
    if stored.revoked_at is not None:
        db.query(RefreshToken).filter(
            RefreshToken.user_id == stored.user_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now})
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token was already revoked.")

    exp = stored.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.query(User).filter(User.id == stored.user_id).first()
    if not user or user.account_status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account unavailable.")

    roles = db.query(UserRole).filter(UserRole.user_id == user.id).all()
    primary_role = roles[0].role if roles else "citizen"
    dept_id = roles[0].department_id if roles else None

    new_access = create_access_token(subject=user.id, role=primary_role, department_id=dept_id)
    new_refresh, new_jti, new_exp = create_refresh_token(subject=user.id)

    stored.revoked_at = now
    stored.replaced_by_jti = new_jti
    db.add(
        RefreshToken(
            id=new_jti,
            user_id=user.id,
            token_hash=hash_token(new_refresh),
            expires_at=new_exp,
        )
    )
    db.commit()

    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        token_type="bearer",
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            preferred_language=user.preferred_language,
            phone_number=user.phone_number,
            account_status=user.account_status,
            roles=[RoleInfo(role=r.role, department_id=r.department_id) for r in roles],
            created_at=user.created_at,
        ),
    )


@router.post("/logout")
def logout_user(
    payload: LogoutRequest = LogoutRequest(),
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer_optional),
    db: Session = Depends(get_db),
):
    """Revokes the current access token JTI and optional refresh token."""
    now = datetime.now(timezone.utc)
    if credentials:
        decoded = decode_token(credentials.credentials, expected_type="access")
        if decoded and decoded.get("jti") and decoded.get("sub"):
            jti = decoded["jti"]
            if not db.query(RevokedAccessToken).filter(RevokedAccessToken.jti == jti).first():
                exp_ts = decoded.get("exp")
                exp_dt = (
                    datetime.fromtimestamp(exp_ts, tz=timezone.utc)
                    if exp_ts
                    else now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
                )
                db.add(RevokedAccessToken(jti=jti, user_id=decoded["sub"], expires_at=exp_dt))

    if payload.refresh_token:
        rt_hash = hash_token(payload.refresh_token)
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == rt_hash).first()
        if stored and stored.revoked_at is None:
            stored.revoked_at = now

    db.commit()
    return {"message": "Logged out successfully."}


@router.get("/demo-config")
def get_demo_config():
    """Reports whether demo quick-switch is enabled (disabled by default in production)."""
    return {
        "demo_enabled": settings.is_demo_enabled,
        "environment": settings.APP_ENV,
    }
