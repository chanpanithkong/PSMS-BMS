"""Password hashing (Argon2id), password policy, session tokens and field encryption."""
import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

import os

# argon2id defaults; reduced cost only for the automated test environment
_hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1) if os.environ.get("APP_ENV") == "test" else PasswordHasher()

# FR-AUTH-009: bundled deny-list of common passwords (extend via deployment if required).
COMMON_PASSWORDS = {
    "password", "password1", "password123", "123456789012", "qwertyuiop12", "letmein12345", "welcome12345",
    "administrator", "passw0rd1234", "iloveyou1234", "changeme1234", "admin1234567", "pawnshop1234",
    "111111111111", "000000000000", "abc123456789", "p@ssw0rd1234", "qwerty123456", "123456123456",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# Constant-time dummy verification for unknown usernames (FR-AUTH-001 AC2: no user enumeration by timing).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def dummy_verify() -> None:
    verify_password(_DUMMY_HASH, "not-the-password")


def password_problems(password: str, username: str | None = None) -> list[str]:
    s = get_settings()
    problems = []
    if len(password) < s.password_min_length:
        problems.append(f"Password must be at least {s.password_min_length} characters")
    if len(password) > 256:
        problems.append("Password is too long")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("Password is too common")
    if username and username.lower() in password.lower():
        problems.append("Password must not contain the username")
    return problems


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _secret() -> bytes:
    key = get_settings().secret_key
    if not key:
        if get_settings().is_production:
            raise RuntimeError("SECRET_KEY must be configured")
        key = "development-only-secret-key-change-me"
    return key.encode()


def keyed_hash(value: str) -> str:
    """HMAC-SHA256 for searchable/unique encrypted fields (customer ID numbers)."""
    normalised = "".join(value.split()).upper()
    return hmac.new(_secret(), normalised.encode(), hashlib.sha256).hexdigest()


def _fernet() -> Fernet:
    key = get_settings().id_encryption_key
    if not key:
        if get_settings().is_production:
            raise RuntimeError("ID_ENCRYPTION_KEY must be configured")
        key = base64.urlsafe_b64encode(hashlib.sha256(_secret()).digest()).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(value: str) -> bytes:
    return _fernet().encrypt(value.encode())


def decrypt(value: bytes) -> str:
    try:
        return _fernet().decrypt(bytes(value)).decode()
    except InvalidToken as exc:
        raise RuntimeError("Unable to decrypt protected field; check ID_ENCRYPTION_KEY") from exc


def mask(last4: str | None) -> str:
    return f"••••{last4}" if last4 else "••••"
