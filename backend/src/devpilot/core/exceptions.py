"""Application exception hierarchy. Messages here are safe to show to clients."""


class DevPilotError(Exception):
    code = "internal_error"
    status_code = 500

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationFailed(DevPilotError):
    code = "validation_failed"
    status_code = 422


class NotFound(DevPilotError):
    code = "not_found"
    status_code = 404


class Conflict(DevPilotError):
    code = "conflict"
    status_code = 409


class PermissionDenied(DevPilotError):
    code = "permission_denied"
    status_code = 403


class ApprovalRequired(PermissionDenied):
    code = "approval_required"


class PathViolation(PermissionDenied):
    code = "path_violation"


class SecretDetected(PermissionDenied):
    code = "secret_detected"


class UpstreamError(DevPilotError):
    code = "upstream_error"
    status_code = 502


class RateLimited(UpstreamError):
    code = "rate_limited"
    status_code = 429


class ModelError(UpstreamError):
    code = "model_error"
