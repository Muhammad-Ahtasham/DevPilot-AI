import pytest

from devpilot.core.exceptions import ApprovalRequired
from devpilot.core.security import (
    ApprovalVerifier,
    find_secrets,
    redact,
    redact_data,
    sign_approval,
)


def test_redacts_tokens_and_headers():
    token = "ghp_" + "b" * 36
    assert token not in redact(f"Authorization: Bearer {token} and {token}")
    assert redact_data({"github_token": "x", "note": token}) == {
        "github_token": "[REDACTED]",
        "note": "[REDACTED]",
    }


def test_detects_secrets_but_not_placeholders():
    assert find_secrets('API_KEY = "s3cr3tvalue123456"')
    assert find_secrets("-----BEGIN RSA PRIVATE KEY-----")
    assert not find_secrets('API_KEY = "your_api_key_here"')
    assert not find_secrets("token = settings.token")


def test_approval_token_is_bound_and_single_use():
    verifier = ApprovalVerifier("s")
    token = sign_approval("s", "create_issue", {"title": "a"})
    with pytest.raises(ApprovalRequired):
        verifier.verify(token, "create_issue", {"title": "changed"})
    with pytest.raises(ApprovalRequired):
        verifier.verify(token, "close_issue", {"title": "a"})
    verifier.verify(token, "create_issue", {"title": "a"})
    with pytest.raises(ApprovalRequired):
        verifier.verify(token, "create_issue", {"title": "a"})


def test_expired_and_forged_tokens_fail():
    with pytest.raises(ApprovalRequired):
        ApprovalVerifier("s").verify(sign_approval("s", "op", {}, ttl_seconds=-1), "op", {})
    with pytest.raises(ApprovalRequired):
        ApprovalVerifier("s").verify(sign_approval("other", "op", {}), "op", {})
    with pytest.raises(ApprovalRequired):
        ApprovalVerifier(None).verify(sign_approval("s", "op", {}), "op", {})
