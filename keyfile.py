"""A visitor's API keys as a passphrase-encrypted file they keep themselves (nothing is stored on the server).

Format: JSON {"format": "infinity-ai-keys", "version": 1, "salt": base64, "token": Fernet token}.
The Fernet key comes from the passphrase with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
import base64
import json
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ITERATIONS = 600_000  # OWASP's 2023 figure for PBKDF2-HMAC-SHA256
MIN_PASSPHRASE = 8
MAX_FILE_BYTES = 16 * 1024


class KeyFileError(ValueError):
    """The file or passphrase is wrong. The message never contains a key or the passphrase."""


def _fernet(passphrase, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(passphrase.encode())))


def encrypt(keys, passphrase):
    if len(passphrase) < MIN_PASSPHRASE:
        raise KeyFileError(f"Use a passphrase of at least {MIN_PASSPHRASE} characters.")
    salt = os.urandom(16)
    token = _fernet(passphrase, salt).encrypt(json.dumps(keys).encode())
    return json.dumps({"format": "infinity-ai-keys", "version": 1, "salt": base64.b64encode(salt).decode(),
                       "token": token.decode()}).encode()


def decrypt(data, passphrase, allowed):
    """The keys in the file, keeping only names in allowed. Raises KeyFileError with a safe message."""
    try:
        if len(data) > MAX_FILE_BYTES:
            raise ValueError
        box = json.loads(data)
        if box.get("format") != "infinity-ai-keys":
            raise ValueError
        salt, token = base64.b64decode(box["salt"]), box["token"].encode()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise KeyFileError("This is not an Infinity AI keys file.") from None
    try:
        keys = json.loads(_fernet(passphrase, salt).decrypt(token))
    except (InvalidToken, ValueError):
        raise KeyFileError("Wrong passphrase, or the file was changed.") from None
    if not isinstance(keys, dict):
        raise KeyFileError("This is not an Infinity AI keys file.")
    return {k: v for k, v in keys.items() if k in allowed and isinstance(v, str) and v}
