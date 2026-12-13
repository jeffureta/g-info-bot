"""gctl: Strictly $0 cost-free Google OpenRouter Info Bot CLI."""

__version__ = "0.1.0"


class GError(Exception):
    """Base error with structured code and CLI exit code."""

    code = "ERROR"
    exit_code = 1

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class CostPolicyBlockedError(GError):
    code = "COST_POLICY_BLOCKED"
    exit_code = 2


class AuthMissingError(GError):
    code = "AUTH_MISSING"
    exit_code = 3


class RateLimitedError(GError):
    code = "RATE_LIMITED"
    exit_code = 4


class ModelUnavailableError(GError):
    code = "MODEL_UNAVAILABLE"
    exit_code = 5


class NetworkError(GError):
    code = "NETWORK_ERROR"
    exit_code = 6
