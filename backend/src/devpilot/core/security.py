"""Secret redaction, secret detection, and approval capability tokens."""

import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Mapping
from typing import Any

from devpilot.core.exceptions import ApprovalRequired

_SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"xox[abpr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
_ASSIGNMENT = re.compile(
    r"""(?i)\b(?:api[_-]?key|secret|token|passw(?:or)?d)\b\s*[:=]\s*["']([^"'\s]{12,})["']"""
)
_PLACEHOLDER = re.compile(r"(?i)(example|changeme|placeholder|dummy|your[_-]|xxxx|<|\$\{)")
_HEADER = re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?(?:bearer|token|basic)\s+)\S+")


def redact(text: str) -> str:
    """Remove anything that looks like a credential from free text."""
    text = _HEADER.sub(r"\1[REDACTED]", text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def redact_data(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, Mapping):
        return {
            key: "[REDACTED]"
            if re.search(r"(?i)(token|secret|password|authorization)", str(key))
            else redact_data(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact_data(item) for item in value]
    return value


def find_secrets(text: str) -> list[str]:
    """Return descriptions (never the values) of likely secrets in text."""
    found: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if any(pattern.search(line) for pattern in _SECRET_PATTERNS):
            found.append(f"line {number}: credential pattern")
            continue
        match = _ASSIGNMENT.search(line)
        if match and not _PLACEHOLDER.search(match.group(1)):
            found.append(f"line {number}: hardcoded secret assignment")
    return found


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def payload_hash(operation: str, arguments: Mapping[str, Any]) -> str:
    body = canonical_json({"operation": operation, "arguments": dict(arguments)})
    return hashlib.sha256(body.encode()).hexdigest()


def sign_approval(
    secret: str, operation: str, arguments: Mapping[str, Any], *, ttl_seconds: int = 120
) -> str:
    """Issue a short-lived capability bound to one exact operation and argument set."""
    expires = int(time.time()) + ttl_seconds
    nonce = secrets.token_hex(8)
    message = f"{expires}.{nonce}.{payload_hash(operation, arguments)}"
    signature = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{nonce}.{signature}"


class ApprovalVerifier:
    """Server-side check of approval tokens. Without a secret every write is refused."""

    def __init__(self, secret: str | None) -> None:
        self._secret = secret
        self._used: set[str] = set()

    def verify(self, token: object, operation: str, arguments: Mapping[str, Any]) -> None:
        if not self._secret:
            raise ApprovalRequired("Write operations are disabled: no approval authority")
        if not isinstance(token, str) or token.count(".") != 2:
            raise ApprovalRequired(f"'{operation}' requires an approved request")
        expires, nonce, signature = token.split(".")
        message = f"{expires}.{nonce}.{payload_hash(operation, arguments)}"
        expected = hmac.new(self._secret.encode(), message.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ApprovalRequired("Approval does not match this exact operation")
        if int(expires) < time.time():
            raise ApprovalRequired("Approval token expired")
        if nonce in self._used:
            raise ApprovalRequired("Approval token already used")
        self._used.add(nonce)
