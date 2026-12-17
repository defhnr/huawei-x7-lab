"""Credenciais locais do laboratório, sem ligação com equipamentos reais."""

import hashlib
import hmac
import secrets

from .state import check


def encode(password):
    salt = secrets.token_bytes(16)
    return (
        salt.hex()
        + hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200000).hex()
    )


def verify(password, encoded):
    try:
        if not isinstance(encoded, str) or len(encoded) != 96:
            return False
        salt = bytes.fromhex(encoded[:32])
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200000).hex()
        return hmac.compare_digest(digest, encoded[32:])
    except (ValueError, TypeError):
        return False


def policy(password, maximum=64):
    check(
        12 <= len(password) <= maximum
        and password.isascii()
        and password.isprintable()
        and not any(c.isspace() for c in password)
        and any(c.isupper() for c in password)
        and any(c.islower() for c in password)
        and any(c.isdigit() for c in password)
        and any(not c.isalnum() for c in password),
        f"Use 12..{maximum} caracteres ASCII, maiúscula, minúscula, número e símbolo, sem espaços",
    )


def record(s, username):
    if username == "root":
        return s["access"]["root"]
    return s["run"]["users"].get(username)


def authenticate(s, username, password):
    value = record(s, username)
    if username == "root" and value is None:
        return hmac.compare_digest(password.encode(), b"admin123")
    if isinstance(value, dict):
        value = value["hash"]
    return verify(password, value)


def must_change(s, username):
    value = record(s, username)
    return (username == "root" and value is None) or (
        isinstance(value, dict) and value.get("must_change", False)
    )


def change_password(s, username, password):
    policy(password)
    check(
        not authenticate(s, username, password), "Use uma senha diferente da anterior"
    )
    value = {"hash": encode(password), "must_change": False}
    if username == "root":
        s["access"]["root"] = value
    else:
        check(username in s["run"]["users"], "Usuário removido; reconecte")
        s["run"]["users"][username] = value
