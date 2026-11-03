"""Offline encrypted checkpoints; the caller authenticates Actions artifact lineage.

Pass explicit state/raw/reports file bytes, never an environment or credential store.
Only ciphertext may be uploaded. Keep the key outside the bundle. Restore requires
a fresh destination; missing checkpoints fail unless bootstrap is explicitly True.
The caller supplies a trusted minimum_sequence to prevent rollback: encryption
alone cannot identify the newest artifact. No network, logging, or token refresh.
Dependency: cryptography==50.0.2 (PyCA, 2026-09-30).
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_FILES = 256
MAX_CONTENT_BYTES = 20 * 1024 * 1024
MAX_BUNDLE_BYTES = 40 * 1024 * 1024
ROOTS = {"state", "raw", "reports"}
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
CREDENTIAL_PATH = re.compile(r"(^|[._-])(credentials?|tokens?|secrets?|cookies?|sessions?|oauth|auth|keychain|env)([._-]|$)", re.I)
CREDENTIAL_FIELD = re.compile(rb'"(?:refresh_token|access_token|user_access_token|tenant_access_token|app_secret|client_secret|password|private_key|authorization|cookie)"\s*:', re.I)
CREDENTIAL_KEYS = {"refreshtoken", "accesstoken", "useraccesstoken", "tenantaccesstoken",
                   "appsecret", "clientsecret", "password", "privatekey", "authorization", "cookie"}


class StateStoreError(ValueError):
    """Fixed error codes only; submitted values never enter exception messages."""


def require(condition, code):
    if not condition:
        raise StateStoreError(code)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "CHECKPOINT_INVALID")
        result[key] = value
    return result


def parse_json(value):
    try:
        return json.loads(value, object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RecursionError):
        raise StateStoreError("CHECKPOINT_INVALID") from None


def decode_key(value):
    """Decode a standard base64 secret containing exactly 32 random bytes."""
    require(bool(value), "STATE_KEY_MISSING")
    try:
        key = base64.b64decode(value, validate=True)
    except (ValueError, TypeError, binascii.Error):
        raise StateStoreError("STATE_KEY_INVALID") from None
    require(len(key) == 32, "STATE_KEY_INVALID")
    return key


def cipher(key):
    require(isinstance(key, bytes) and len(key) == 32, "STATE_KEY_INVALID")
    return AESGCM(key)


def aad(context):
    require(isinstance(context, dict) and set(context) == {"repository", "workflow", "scope"}, "CHECKPOINT_CONTEXT_INVALID")
    require(all(isinstance(x, str) and 0 < len(x) <= 512 for x in context.values()), "CHECKPOINT_CONTEXT_INVALID")
    return json_bytes({"format": "gtm-checkpoint-v1", "context": context})


def instant(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(parsed.tzinfo is not None, "CHECKPOINT_INVALID")
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise StateStoreError("CHECKPOINT_INVALID") from None


def credential_fields(content):
    if CREDENTIAL_FIELD.search(content):
        return True
    try:
        pending = [json.loads(content)]
    except (ValueError, UnicodeError):
        return False  # Non-JSON text is allowed; callers still must exclude credentials.
    except RecursionError:
        raise StateStoreError("CHECKPOINT_INVALID") from None
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if any(re.sub(r"[_-]", "", key).lower() in CREDENTIAL_KEYS for key in value):
                return True
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return False


def validate_files(files, key):
    require(isinstance(files, dict) and 0 < len(files) <= MAX_FILES, "CHECKPOINT_INVALID")
    require(any(isinstance(p, str) and p.startswith("state/") for p in files), "CHECKPOINT_INVALID")
    total, seen = 0, set()
    for name, content in files.items():
        require(isinstance(name, str), "CHECKPOINT_UNSAFE_PATH")
        parts = name.split("/")
        require(len(parts) >= 2 and parts[0] in ROOTS and all(PART.fullmatch(x) and x not in {".", ".."} for x in parts), "CHECKPOINT_UNSAFE_PATH")
        require(not any(CREDENTIAL_PATH.search(x) for x in parts), "CHECKPOINT_CREDENTIALS_FORBIDDEN")
        folded = name.casefold()
        require(folded not in seen, "CHECKPOINT_UNSAFE_PATH")
        seen.add(folded)
        require(isinstance(content, bytes), "CHECKPOINT_INVALID")
        total += len(content)
        require(total <= MAX_CONTENT_BYTES, "CHECKPOINT_TOO_LARGE")
        require(not credential_fields(content) and key not in content and base64.b64encode(key) not in content, "CHECKPOINT_CREDENTIALS_FORBIDDEN")
    require(not any(str(p).casefold() in seen for name in files for p in PurePosixPath(name).parents if str(p) != "."), "CHECKPOINT_UNSAFE_PATH")


def seal_bundle(files, key, *, context, sequence, created_at):
    """Return AES-256-GCM bytes. No paths, scope, or timestamps are plaintext."""
    aes = cipher(key)
    associated = aad(context)
    require(type(sequence) is int and sequence >= 1, "CHECKPOINT_INVALID")
    instant(created_at)
    validate_files(files, key)
    payload = {"sequence": sequence, "created_at": created_at,
               "files": {name: base64.b64encode(data).decode() for name, data in files.items()}}
    nonce = os.urandom(12)
    encrypted = aes.encrypt(nonce, json_bytes(payload), associated)
    envelope = json_bytes({"version": 1, "nonce": base64.b64encode(nonce).decode(),
                           "ciphertext": base64.b64encode(encrypted).decode()})
    require(len(envelope) <= MAX_BUNDLE_BYTES, "CHECKPOINT_TOO_LARGE")
    return envelope


def open_bundle(bundle, key, *, context, minimum_sequence=1, now=None, max_age_seconds=90 * 86400):
    """Authenticate and fully validate before returning any plaintext file bytes."""
    aes, associated = cipher(key), aad(context)
    require(isinstance(bundle, bytes) and len(bundle) <= MAX_BUNDLE_BYTES, "CHECKPOINT_TOO_LARGE")
    envelope = parse_json(bundle)
    require(isinstance(envelope, dict) and set(envelope) == {"version", "nonce", "ciphertext"} and type(envelope["version"]) is int and envelope["version"] == 1, "CHECKPOINT_INVALID")
    try:
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        ciphertext = base64.b64decode(envelope["ciphertext"], validate=True)
    except (ValueError, TypeError, binascii.Error):
        raise StateStoreError("CHECKPOINT_INVALID") from None
    require(len(nonce) == 12, "CHECKPOINT_INVALID")
    try:
        payload = parse_json(aes.decrypt(nonce, ciphertext, associated))
    except InvalidTag:
        raise StateStoreError("CHECKPOINT_AUTH_FAILED") from None
    require(isinstance(payload, dict) and set(payload) == {"sequence", "created_at", "files"}, "CHECKPOINT_INVALID")
    require(type(minimum_sequence) is int and minimum_sequence >= 1 and type(payload["sequence"]) is int, "CHECKPOINT_INVALID")
    require(payload["sequence"] >= minimum_sequence, "CHECKPOINT_STALE")
    require(type(max_age_seconds) is int and max_age_seconds > 0, "CHECKPOINT_INVALID")
    current = datetime.now(timezone.utc) if now is None else instant(now)
    age = current - instant(payload["created_at"])
    require(-timedelta(minutes=5) <= age <= timedelta(seconds=max_age_seconds), "CHECKPOINT_STALE")
    require(isinstance(payload["files"], dict), "CHECKPOINT_INVALID")
    try:
        files = {name: base64.b64decode(value, validate=True) for name, value in payload["files"].items()}
    except (ValueError, TypeError, binascii.Error):
        raise StateStoreError("CHECKPOINT_INVALID") from None
    validate_files(files, key)
    return {"sequence": payload["sequence"], "created_at": payload["created_at"], "files": files}


def restore_checkpoint(checkpoint, destination, key, *, context, bootstrap=False, **checks):
    """Restore to a NEW private directory; None means explicit first-run bootstrap.

    `checkpoint=None` is allowed only when the caller confirmed no prior artifact.
    Bootstrap never bypasses authentication, stale-state, or malformed-file errors.
    """
    cipher(key)
    aad(context)
    require(type(bootstrap) is bool, "CHECKPOINT_INVALID")
    try:
        missing = checkpoint is None or (not Path(checkpoint).exists() and not Path(checkpoint).is_symlink())
        if missing:
            require(bootstrap, "CHECKPOINT_MISSING")
            return None
        checkpoint = Path(checkpoint)
        require(not checkpoint.is_symlink() and checkpoint.is_file(), "CHECKPOINT_UNSAFE_PATH")
        with checkpoint.open("rb") as handle:
            bundle = handle.read(MAX_BUNDLE_BYTES + 1)
        opened = open_bundle(bundle, key, context=context, **checks)
        destination = Path(destination)
        require(destination.name not in {"", ".", ".."}, "CHECKPOINT_UNSAFE_PATH")
        destination = destination.parent.resolve(strict=True) / destination.name
        require(not destination.exists() and not destination.is_symlink(), "CHECKPOINT_DESTINATION_EXISTS")
        destination.mkdir(mode=0o700)
        try:
            for name, data in opened["files"].items():
                target = destination / name
                parent = destination
                for part in PurePosixPath(name).parts[:-1]:
                    parent = parent / part
                    parent.mkdir(exist_ok=True, mode=0o700)
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
        except OSError:
            shutil.rmtree(destination, ignore_errors=True)
            raise
        return {"sequence": opened["sequence"], "created_at": opened["created_at"], "file_count": len(opened["files"])}
    except OSError:
        raise StateStoreError("CHECKPOINT_IO_ERROR") from None
