"""Mots de passe, jetons d'accès, chiffrement des jetons de sources, filtrage des logs."""
import base64
import hashlib
import hmac
import logging
import re
import secrets

from cryptography.fernet import Fernet

from .config import settings


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return "pbkdf2$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(s), 310_000)
        return hmac.compare_digest(dk, base64.b64decode(h))
    except Exception:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TokenCipher:
    """Chiffre les jetons OAuth des sources. Obligatoire en mode hébergé."""

    def __init__(self, key: str | None = None) -> None:
        key = key if key is not None else settings().token_encryption_key
        if not key:
            if settings().hosted:
                raise RuntimeError("TOKEN_ENCRYPTION_KEY requise en mode hébergé")
            self._f = None
        else:
            self._f = Fernet(key.encode())

    @property
    def enabled(self) -> bool:
        return self._f is not None

    def encrypt(self, value: str) -> str:
        if self._f is None:
            raise RuntimeError("Chiffrement non configuré : connexion de source refusée")
        return self._f.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        if self._f is None:
            raise RuntimeError("Chiffrement non configuré")
        return self._f.decrypt(value.encode()).decode()


_SECRET_RE = re.compile(r"(?i)(bearer\s+[a-z0-9._\-]+|access_token=[^&\s]+|refresh_token=[^&\s]+|password=[^&\s]+|\"(access_token|refresh_token|password)\"\s*:\s*\"[^\"]+\")")


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _SECRET_RE.sub("[MASQUÉ]", str(record.msg))
        if record.args:
            record.args = tuple(_SECRET_RE.sub("[MASQUÉ]", str(a)) for a in record.args)
        return True


def redact(text: str) -> str:
    return _SECRET_RE.sub("[MASQUÉ]", text)


def install_log_redaction() -> None:
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for h in root.handlers:
        h.addFilter(RedactingFilter())
