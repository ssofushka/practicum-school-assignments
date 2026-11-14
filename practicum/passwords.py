"""Password hashing primitives for future account-based authentication.

This module deliberately does not enable public registration or replace the
existing demo teacher key. It uses the Python standard library (scrypt).
"""

import hashlib
import hmac
import secrets

ALGORITHM = "scrypt"
N = 2**14
R = 8
P = 1
SALT_BYTES = 16
KEY_BYTES = 32


def hash_password(password: str) -> str:
    """Hash a password with a random salt; never persist the raw password."""
    if not isinstance(password, str) or not 8 <= len(password) <= 1024:
        raise ValueError("Password must contain between 8 and 1024 characters")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=KEY_BYTES)
    return "$".join((ALGORITHM, str(N), str(R), str(P), salt.hex(), digest.hex()))


def verify_password(password: str, encoded: str) -> bool:
    """Verify a stored hash without accepting arbitrary resource-cost parameters."""
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    if not 1 <= len(password) <= 1024:
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        if (algorithm, n, r, p) != (ALGORITHM, str(N), str(R), str(P)):
            return False
        if len(salt_hex) != SALT_BYTES * 2 or len(digest_hex) != KEY_BYTES * 2:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=KEY_BYTES)
    except (ValueError, TypeError, OverflowError):
        return False
    return hmac.compare_digest(actual, expected)
