"""Safe transport errors that do not include raw URLs or request headers."""

from enum import StrEnum


class ErrorCategory(StrEnum):
    DNS = "dns_failure"
    DESTINATION = "destination_policy_violation"
    CONNECT = "connection_failure"
    CONNECT_TIMEOUT = "connection_timeout"
    READ_TIMEOUT = "read_timeout"
    DEADLINE = "deadline_exceeded"
    TLS = "tls_verification_failure"
    HTTP_STATUS = "http_status_failure"
    REDIRECT = "redirect_policy_failure"
    SIZE = "response_size_limit"
    ENCODING = "unsupported_content_encoding"
    TRANSPORT = "transport_failure"


class TransportError(Exception):
    """A classified, redacted transport failure."""

    def __init__(self, category: ErrorCategory, message: str) -> None:
        super().__init__(message)
        self.category = category
