"""Current-user DPAPI envelope and authenticated, row-bound workspace values."""

import json
import secrets
import sys
import warnings
from getpass import GetPassWarning, getpass

import pywintypes  # type: ignore[import-untyped]
import win32crypt  # type: ignore[import-untyped]
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

DOMAIN = b"InvoiceGuard/store/v4"


def prompt(new: bool, *, recovery: bool = False) -> str:
    if not sys.stdin.isatty():
        raise ValueError("Open an interactive terminal to unlock retained data.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        label = "recovery" if recovery else "workspace"
        password = getpass(("New " if new else "") + label + " passphrase: ")
        if new and password != getpass("Confirm passphrase: "):
            raise ValueError("Passphrases differ.")
        return password


def wrap(password: str, salt: bytes) -> AESGCM:
    if len(password) < 12 or not password.strip():
        raise ValueError("Use a passphrase of at least 12 characters.")
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536)
    return AESGCM(kdf.derive(password.encode()))


def protect(password: str) -> bytes:
    return protect_key(password, AESGCM.generate_key(bit_length=256))


def protect_key(password: str, key: bytes) -> bytes:
    if len(key) != 32:
        raise ValueError("Invalid workspace key.")
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    wrapped = wrap(password, salt).encrypt(nonce, key, DOMAIN)
    return bytes(
        win32crypt.CryptProtectData(
            salt + nonce + wrapped, "InvoiceGuard", None, None, None, 1
        )
    )


def unlock(password: str, envelope: bytes) -> AESGCM:
    return AESGCM(workspace_key(password, envelope))


def workspace_key(password: str, envelope: bytes) -> bytes:
    try:
        _, data = win32crypt.CryptUnprotectData(envelope, None, None, None, 1)
        if len(data) != 76:
            raise ValueError
        return wrap(password, data[:16]).decrypt(data[16:28], data[28:], DOMAIN)
    except (pywintypes.error, InvalidTag, ValueError, TypeError):
        raise ValueError(
            "Cannot unlock workspace. Check passphrase, Windows account and store integrity."
        ) from None


def transform(
    cipher: AESGCM | None, writing: bool, value: bytes | str | None, *identity: object
) -> bytes | str | None:
    # The in-memory connection needs no disk protection. LEFT JOIN can yield NULL.
    if cipher is None or value is None:
        return value
    aad = DOMAIN + json.dumps(identity, separators=(",", ":")).encode()
    if writing:
        nonce = secrets.token_bytes(12)
        raw = value.encode() if isinstance(value, str) else value
        return nonce + cipher.encrypt(nonce, raw, aad)
    if not isinstance(value, bytes):
        raise ValueError("Expected encrypted workspace value")
    raw = cipher.decrypt(value[:12], value[12:], aad)
    return raw if identity[0] in ("asset", "private-download-v1") else raw.decode()
