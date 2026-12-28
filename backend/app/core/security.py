import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from argon2 import PasswordHasher, Type as Argon2Type
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from jose import JWTError, jwt
from app.core.config import settings

ALGORITHM = settings.JWT_ALGORITHM

_argon2_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Argon2Type.ID,
)


def hash_password(password: str) -> str:
    """Secure password hashing using Argon2id."""
    return _argon2_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain password against Argon2id or legacy PBKDF2-HMAC-SHA256 hashes."""
    try:
        if not hashed_password or not plain_password:
            return False
        if hashed_password.startswith("$argon2"):
            return _argon2_hasher.verify(hashed_password, plain_password)
        if hashed_password.startswith("pbkdf2:sha256:"):
            parts = hashed_password.split("$")
            if len(parts) != 3:
                return False
            header = parts[0]
            iterations = int(header.split(":")[2])
            salt = parts[1]
            expected_hex = parts[2]
            computed_bytes = hashlib.pbkdf2_hmac(
                "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), iterations
            )
            return secrets.compare_digest(computed_bytes.hex(), expected_hex)
        return False
    except (VerifyMismatchError, InvalidHashError, Exception):
        return False


def needs_rehash(hashed_password: str) -> bool:
    """Returns True if a stored hash uses legacy PBKDF2 or outdated Argon2 parameters."""
    if not hashed_password:
        return True
    if not hashed_password.startswith("$argon2id$"):
        return True
    try:
        return _argon2_hasher.check_needs_rehash(hashed_password)
    except Exception:
        return True


def hash_token(token: str) -> str:
    """Deterministic SHA-256 digest for storing refresh tokens safely."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    subject: str,
    role: str = "citizen",
    department_id: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """Creates a signed JWT access token with unique JTI."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "exp": expire,
        "iat": now,
        "iss": "jansahayak-ai",
    }
    if department_id:
        to_encode["department_id"] = str(department_id)
    if extra_claims:
        to_encode.update(extra_claims)

    encoded_jwt = jwt.encode(to_encode, settings.effective_jwt_secret, algorithm=ALGORITHM)
    return encoded_jwt


def create_refresh_token(
    subject: str,
    jti: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    """Creates a signed JWT refresh token and returns (token, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    token_jti = jti or str(uuid.uuid4())
    expire = now + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "type": "refresh",
        "jti": token_jti,
        "exp": expire,
        "iat": now,
        "iss": "jansahayak-ai",
    }
    encoded_jwt = jwt.encode(to_encode, settings.effective_jwt_secret, algorithm=ALGORITHM)
    return encoded_jwt, token_jti, expire


def decode_token(token: str, expected_type: Optional[str] = "access") -> Optional[Dict[str, Any]]:
    """Decodes and validates a JWT token, checking expected token type."""
    try:
        payload = jwt.decode(
            token,
            settings.effective_jwt_secret,
            algorithms=[ALGORITHM],
            options={"verify_aud": False},
        )
        token_type = payload.get("type")
        if expected_type and token_type and token_type != expected_type:
            return None
        return payload
    except JWTError:
        return None


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decodes and validates an access JWT token."""
    return decode_token(token, expected_type="access")
